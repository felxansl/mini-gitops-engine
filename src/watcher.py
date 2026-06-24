# mini-gitops-engine/src/watcher.py
"""
Repository watcher module using GitPython.

Responsibilities:
- Clone the remote repository if the local folder does not exist.
- Run `git pull` if the repository has already been cloned.
- Compare the last commit hash before and after the pull.
- Return True if new changes were detected, False otherwise.
"""

from __future__ import annotations

import logging
from pathlib import Path

import git
from git import Repo, GitCommandError, InvalidGitRepositoryError

logger = logging.getLogger(__name__)


class GitWatcher:
    """
    Encapsulates the logic for watching a remote Git repository.

    Attributes:
        repo_url: Remote repository URL (HTTPS or SSH).
        local_path: Local directory where the repo is cloned/updated.
        branch: Branch to monitor (default: 'main').
    """

    def __init__(self, repo_url: str, local_path: Path, branch: str = "main") -> None:
        self.repo_url = repo_url
        self.local_path = local_path
        self.branch = branch
        self._repo: Repo | None = None
        self._last_commit_sha: str | None = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def sync(self) -> bool:
        """
        Synchronize the local repository with the remote.

        - If the local directory does not exist or is not a valid Git repo,
          clone the repository from scratch.
        - If it exists, run `git pull` on the configured branch.
        - Compare the commit SHA before and after to detect changes.

        Returns:
            True  → new commits detected (changes to process).
            False → repository already up-to-date.

        Raises:
            GitCommandError: If clone/pull fails (network, auth, etc.).
        """
        try:
            self._repo = self._open_or_clone()
        except GitCommandError as exc:
            logger.error("Error accessing remote repository: %s", exc)
            raise

        sha_before = self._last_commit_sha
        sha_after = self._get_head_sha()

        if sha_before is None:
            # First run: no previous SHA → treat as change
            logger.info("First sync. Initial commit: %s", sha_after[:8])
            self._last_commit_sha = sha_after
            return True

        if sha_before == sha_after:
            logger.debug("No changes. Current commit: %s", sha_after[:8])
            return False

        logger.info("Change detected! %s → %s", sha_before[:8], sha_after[:8])
        self._last_commit_sha = sha_after
        return True

    # ------------------------------------------------------------------
    # Private methods
    # ------------------------------------------------------------------

    def _open_or_clone(self) -> Repo:
        """
        Try to open an existing repo; if it fails, clone from the remote.
        If the repo exists, run pull to fetch the latest changes.
        """
        if self.local_path.exists():
            try:
                repo = Repo(self.local_path)
                logger.debug("Local repository found at '%s'. Running pull...", self.local_path)
                self._pull(repo)
                return repo
            except InvalidGitRepositoryError:
                logger.warning("'%s' exists but is not a valid Git repository. Removing and re-cloning...", self.local_path)
                import shutil

                shutil.rmtree(self.local_path)

        # Directory doesn't exist or was removed: clone from scratch
        logger.info("Cloning '%s' into '%s' (branch: %s)...", self.repo_url, self.local_path, self.branch)
        repo = Repo.clone_from(url=self.repo_url, to_path=self.local_path, branch=self.branch, depth=1)
        logger.info("Repository cloned successfully.")
        return repo

    def _pull(self, repo: Repo) -> None:
        """
        Run `git pull origin <branch>` in the given repository.

        Args:
            repo: An opened git.Repo instance.

        Raises:
            GitCommandError: If the pull fails (conflicts, network, etc.).
        """
        origin = repo.remotes.origin
        # fetch_info is a list of FetchInfo with pull results
        fetch_info = origin.pull(self.branch)
        for info in fetch_info:
            logger.debug("Pull info: %s", info.note if info.note else "OK")

    def _get_head_sha(self) -> str:
        """Return the full SHA of the current HEAD commit."""
        if self._repo is None:
            raise RuntimeError("Repository has not been initialized.")
        return self._repo.head.commit.hexsha


# ---------------------------------------------------------------------------
# Convenience (facade) function
# ---------------------------------------------------------------------------

def create_watcher(repo_url: str, local_path: Path, branch: str = "main") -> GitWatcher:
    """
    Create and initialize a GitWatcher instance.

    Args:
        repo_url: Remote repository URL.
        local_path: Local destination directory.
        branch: Branch to track.

    Returns:
        A ready-to-use GitWatcher instance.
    """
    return GitWatcher(repo_url=repo_url, local_path=local_path, branch=branch)
