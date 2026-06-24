# mini-gitops-engine/src/main.py
"""
Main entry point for the Mini GitOps Engine.

Provides a Typer CLI that:
- Accepts configuration arguments (repo URL, interval, branch, etc.).
- Starts the reconciliation loop which runs indefinitely with a configurable delay.
- Handles errors resiliently: invalid YAML or network failures
  DO NOT kill the process; errors are logged and retried on the next cycle.
"""

from __future__ import annotations

import logging
import sys
import time
from pathlib import Path
from typing import Annotated

import typer
from pydantic import ValidationError

from src.deployer import Deployer
from src.validator import load_and_validate
from src.watcher import create_watcher

# ---------------------------------------------------------------------------
# Root logger configuration
# ---------------------------------------------------------------------------

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)-8s] %(name)s: %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[logging.StreamHandler(sys.stdout)],
)
logger = logging.getLogger("gitops-engine")

# ---------------------------------------------------------------------------
# Typer app
# ---------------------------------------------------------------------------

app = typer.Typer(
    name="mini-gitops-engine",
    help=(
        "Mini GitOps Engine: watch a config.yaml in GitHub "
        "and reconcile local Docker state."
    ),
    add_completion=False,
)

# ---------------------------------------------------------------------------
# Main command
# ---------------------------------------------------------------------------

@app.command()
def run(
    repo_url: Annotated[
        str,
        typer.Argument(
            help="URL of the GitHub repository to watch. "
                 "E.g.: https://github.com/user/my-repo.git"
        ),
    ],
    config_file: Annotated[
        str,
        typer.Option(
            "--config-file",
            "-c",
            help="Relative path to the YAML file inside the repository.",
        ),
    ] = "config/config.yaml",
    branch: Annotated[
        str,
        typer.Option(
            "--branch",
            "-b",
            help="Branch to watch.",
        ),
    ] = "main",
    interval: Annotated[
        int,
        typer.Option(
            "--interval",
            "-i",
            help="Interval in seconds between reconciliation cycles.",
            min=5,
        ),
    ] = 20,
    local_repo_dir: Annotated[
        str,
        typer.Option(
            "--local-dir",
            help="Local directory where the repository will be cloned/updated.",
        ),
    ] = "./repo",
    verbose: Annotated[
        bool,
        typer.Option(
            "--verbose",
            "-v",
            help="Enable DEBUG level logging.",
        ),
    ] = False,
) -> None:
    """
    Start the GitOps reconciliation loop.

    Watches REPO_URL and applies changes from CONFIG_FILE to Docker every INTERVAL seconds.
    """
    # Adjust log level if verbose requested
    if verbose:
        logging.getLogger().setLevel(logging.DEBUG)
        logger.debug("Verbose mode enabled.")

    local_path = Path(local_repo_dir).resolve()
    config_path = local_path / config_file

    # --- Startup banner ---
    typer.echo(
        typer.style(
            "\n🚀  Mini GitOps Engine starting...",
            fg=typer.colors.BRIGHT_GREEN,
            bold=True,
        )
    )
    logger.info("Remote repo       : %s", repo_url)
    logger.info("Branch            : %s", branch)
    logger.info("Local directory   : %s", local_path)
    logger.info("Config file       : %s", config_path)
    logger.info("Interval          : %d seconds", interval)

    # --- Initialize components ---
    watcher = create_watcher(repo_url=repo_url, local_path=local_path, branch=branch)

    # Initialize Docker client ONCE (persistent connection)
    try:
        deployer = Deployer()
    except Exception as exc:  # noqa: BLE001
        logger.critical("Failed to initialize Docker client: %s", exc)
        raise typer.Exit(code=1) from exc

    # ---------------------------------------------------------------------------
    # Main reconciliation loop
    # ---------------------------------------------------------------------------
    logger.info("Entering reconciliation loop. Ctrl+C to stop.\n")

    try:
        while True:
            cycle_start = time.monotonic()
            logger.info("─── Start reconciliation cycle ───")

            try:
                # ── Step 1: Sync repository ──────────────────────
                has_changes = watcher.sync()

                # ── Step 2: If changes, validate and deploy ─────
                if has_changes:
                    try:
                        config = load_and_validate(config_path)
                    except FileNotFoundError as exc:
                        logger.error(
                            "Configuration file not found: %s. Is the path in the repo correct?",
                            exc,
                        )
                        # Not fatal: wait for next commit that fixes the path
                        _wait_for_next_cycle(interval, cycle_start)
                        continue
                    except Exception as exc:  # noqa: BLE001
                        # Catch YAML/Pydantic errors without breaking the loop
                        _log_config_error(exc)
                        _wait_for_next_cycle(interval, cycle_start)
                        continue

                    # ── Step 3: Reconcile Docker state ────────────
                    try:
                        deployer.reconcile(config)
                    except Exception as exc:  # noqa: BLE001
                        logger.error(
                            "Error during Docker reconciliation: %s",
                            exc,
                            exc_info=verbose,  # Full stack trace in verbose mode
                        )
                        # Also not fatal: Docker might be temporarily unavailable
                else:
                    logger.info("No changes detected in repository. Nothing to reconcile.")

            except Exception as exc:  # noqa: BLE001
                # Network errors during git pull/clone
                logger.error("Error in Git sync cycle: %s", exc, exc_info=verbose)

            _wait_for_next_cycle(interval, cycle_start)

    except KeyboardInterrupt:
        typer.echo(typer.style("\n👋  Mini GitOps Engine stopped by user.", fg=typer.colors.YELLOW))
    finally:
        deployer.close()
        logger.info("Resources released. Goodbye.")


# ---------------------------------------------------------------------------
# Loop helpers
# ---------------------------------------------------------------------------

def _log_config_error(exc: Exception) -> None:
    """
    Log configuration errors in a friendly manner.

    - Pydantic ValidationError → show field errors.
    - Other errors → log the full message.
    """
    if isinstance(exc, ValidationError):
        # Pydantic v2: errors() returns a list of dicts with details
        error_summary = "; ".join(
            f"[{'.'.join(str(loc) for loc in e['loc'])}] {e['msg']}" for e in exc.errors()
        )
        logger.error(
            "The config.yaml failed schema validation. Errors: %s. "
            "Fix the YAML in GitHub and the next cycle will retry.",
            error_summary,
        )
    else:
        logger.error(
            "Error processing the configuration file: %s. The engine will continue waiting for a corrected version.",
            exc,
        )


def _wait_for_next_cycle(interval: int, cycle_start: float) -> None:
    """
    Sleep the remaining time of the interval to keep a steady cadence.

    If the cycle took longer than the interval, do not sleep (avoid accumulating drift).
    """
    elapsed = time.monotonic() - cycle_start
    sleep_time = max(0, interval - elapsed)
    logger.info("─── End cycle (duration: %.2fs). Next cycle in %.0fs. ───\n", elapsed, sleep_time)
    if sleep_time > 0:
        time.sleep(sleep_time)


# ---------------------------------------------------------------------------
# Entrypoint
# ---------------------------------------------------------------------------

def main() -> None:
    """Entrypoint registered in pyproject.toml / setup.cfg."""
    app()


if __name__ == "__main__":
    main()
