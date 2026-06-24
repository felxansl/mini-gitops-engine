# mini-gitops-engine/src/deployer.py
"""
Docker container orchestration module using the official SDK (docker==7.1.0).

Responsibilities:
1. Connect to the local Docker socket (/var/run/docker.sock).
2. Check if a container exists with the application name.
3. If it exists and its configuration differs → stop and remove it.
4. Pull the image (docker pull) and start a new container
   with ports and environment variables from config.yaml.
"""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

import docker
import docker.errors
from docker import DockerClient
from docker.models.containers import Container

if TYPE_CHECKING:
    from src.validator import AppConfig

logger = logging.getLogger(__name__)

# Maximum time (seconds) to wait for a container to stop
STOP_TIMEOUT_SECONDS = 10


class Deployer:
    """
    Docker container orchestrator based on AppConfig.

    Attributes:
        client: Docker client instance connected to the local socket.
    """

    def __init__(self) -> None:
        """
        Initialize connection to the Docker daemon using environment
        configuration (DOCKER_HOST or default socket).
        """
        try:
            # from_env() detects DOCKER_HOST, TLS, etc.
            self.client: DockerClient = docker.from_env()
            self.client.ping()  # Verify daemon is reachable
            logger.info("Docker daemon connection established.")
        except docker.errors.DockerException as exc:
            logger.critical(
                "Could not connect to Docker daemon: %s. "
                "Is Docker running? Do you have permissions on the socket?",
                exc,
            )
            raise

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def reconcile(self, config: "AppConfig") -> None:
        """
        Main entry point of the reconciliation loop.

        Compares desired state (config) with the current Docker state
        and applies necessary changes.

        Args:
            config: Validated AppConfig instance.
        """
        logger.info("Starting reconciliation for app '%s'...", config.application_name)

        existing = self._find_container(config.application_name)

        if existing is not None:
            if self._needs_update(existing, config):
                logger.info(
                    "Configuration change detected. Stopping existing container '%s'...",
                    config.application_name,
                )
                self._stop_and_remove(existing)
                self._pull_and_run(config)
            else:
                logger.info("Container '%s' is already up-to-date. No changes.", config.application_name)
        else:
            logger.info("No container found for '%s'. Deploying...", config.application_name)
            self._pull_and_run(config)

    # ------------------------------------------------------------------
    # Private methods
    # ------------------------------------------------------------------

    def _find_container(self, name: str) -> Container | None:
        """
        Find a container (running or stopped) by exact name.

        Args:
            name: Container name to search for.

        Returns:
            Container object if found, otherwise None.
        """
        try:
            # list() with all=True includes stopped containers
            containers = self.client.containers.list(
                all=True,
                filters={"name": f"^/{name}$"},
            )
            if containers:
                container = containers[0]
                logger.debug("Container found: '%s' (status: %s).", name, container.status)
                return container
        except docker.errors.DockerException as exc:
            logger.error("Error while searching for container '%s': %s", name, exc)
        return None

    def _needs_update(self, container: Container, config: "AppConfig") -> bool:
        """
        Determine whether the existing container needs to be recreated.

        Update conditions:
        - Container image differs from config.image.
        - Published ports differ from the mapping in config.

        Args:
            container: Current Docker container (running or stopped).
            config: Desired configuration.

        Returns:
            True if differences are detected, False if everything matches.
        """
        container.reload()  # Refresh attributes from the daemon

        # --- Compare image ---
        # The Image attribute may be like "nginx:alpine" or a sha256 ID
        current_image = container.attrs.get("Config", {}).get("Image", "")
        if current_image != config.image:
            logger.info("Image difference: current='%s' vs desired='%s'.", current_image, config.image)
            return True

        # --- Compare ports ---
        # HostConfig.PortBindings format:
        # {"80/tcp": [{"HostIp": "", "HostPort": "8080"}]}
        port_bindings = container.attrs.get("HostConfig", {}).get("PortBindings") or {}
        expected_container_port = f"{config.port_mapping.container_port}/tcp"
        expected_host_port = str(config.port_mapping.host_port)

        current_host_port = None
        if expected_container_port in port_bindings:
            bindings = port_bindings[expected_container_port]
            if bindings:
                current_host_port = bindings[0].get("HostPort")

        if current_host_port != expected_host_port:
            logger.info(
                "Port difference: current='%s' vs desired='%s' (for %s).",
                current_host_port,
                expected_host_port,
                expected_container_port,
            )
            return True

        return False

    def _stop_and_remove(self, container: Container) -> None:
        """
        Safely stop and remove a container.

        Args:
            container: Container to stop and remove.
        """
        try:
            if container.status == "running":
                logger.info("Stopping container '%s'...", container.name)
                container.stop(timeout=STOP_TIMEOUT_SECONDS)

            logger.info("Removing container '%s'...", container.name)
            container.remove(force=True)
            logger.info("Container '%s' removed successfully.", container.name)

        except docker.errors.APIError as exc:
            logger.error("Error stopping/removing container '%s': %s", container.name, exc)
            raise

    def _pull_and_run(self, config: "AppConfig") -> None:
        """
        Pull the Docker image and start the new container.

        Args:
            config: Validated configuration with image, ports and environment.
        """
        # --- 1. Pull image ---
        logger.info("Pulling image '%s'...", config.image)
        try:
            self.client.images.pull(config.image)
            logger.info("Image '%s' pulled successfully.", config.image)
        except docker.errors.ImageNotFound:
            logger.error("Image '%s' not found in registry. Check name and tag.", config.image)
            raise
        except docker.errors.APIError as exc:
            logger.error("Error pulling image '%s': %s", config.image, exc)
            raise

        # --- 2. Prepare port configuration ---
        # SDK format: {"80/tcp": ("0.0.0.0", 8080)}
        ports = {f"{config.port_mapping.container_port}/tcp": ("0.0.0.0", config.port_mapping.host_port)}

        # --- 3. Prepare environment variables ---
        # SDK accepts a dict or a list of strings "KEY=VALUE"
        environment = config.environment or {}

        # --- 4. Start the container ---
        logger.info(
            "Starting container '%s' with image '%s' (port %s → %s)...",
            config.application_name,
            config.image,
            config.port_mapping.container_port,
            config.port_mapping.host_port,
        )
        try:
            container: Container = self.client.containers.run(
                image=config.image,
                name=config.application_name,
                ports=ports,
                environment=environment,
                detach=True,  # Run in background
                restart_policy={"Name": "unless-stopped"},
            )
            logger.info("✓ Container '%s' started successfully (ID: %s).", config.application_name, container.short_id)
        except docker.errors.ContainerError as exc:
            logger.error("Container failed to start: %s", exc)
            raise
        except docker.errors.APIError as exc:
            logger.error("Docker API error while creating container '%s': %s", config.application_name, exc)
            raise

    def close(self) -> None:
        """Close the connection to the Docker daemon."""
        self.client.close()
        logger.debug("Docker daemon connection closed.")
