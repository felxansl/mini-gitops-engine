# mini-gitops-engine/src/validator.py
"""
YAML schema validation module using Pydantic v2.

Responsibilities:
- Define the expected data model for config.yaml.
- Validate that values meet business constraints
  (e.g., ports in valid range, Docker image format).
- Read and parse the YAML file from disk.
"""

from __future__ import annotations

import re
import logging
from pathlib import Path
from typing import Annotated

import yaml
from pydantic import BaseModel, Field, field_validator, model_validator

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Reusable annotated types
# ---------------------------------------------------------------------------

# Valid TCP/UDP port: 1–65535
ValidPort = Annotated[int, Field(ge=1, le=65535)]


# ---------------------------------------------------------------------------
# Sub-models
# ---------------------------------------------------------------------------

class PortMapping(BaseModel):
    """Port mapping: host ↔ container."""

    container_port: ValidPort = Field(description="Port exposed by the application inside the container.")
    host_port: ValidPort = Field(description="Port accessible on the host machine.")


# ---------------------------------------------------------------------------
# Main model
# ---------------------------------------------------------------------------

class AppConfig(BaseModel):
    """
    Full schema for config.yaml.

    Example valid YAML:
        application_name: "my-web-app"
        image: "nginx:1.27-alpine"
        port_mapping:
          container_port: 80
          host_port: 8080
        environment:
          APP_ENV: production
    """

    application_name: str = Field(
        min_length=1,
        max_length=128,
        description="Unique application name. Used as the container name.",
    )

    image: str = Field(
        description=(
            "Docker image to deploy. "
            "Valid formats: 'nginx', 'nginx:alpine', 'registry.io/org/app:v1.2'."
        )
    )

    port_mapping: PortMapping = Field(description="Host:container port mapping configuration.")

    environment: dict[str, str] | None = Field(
        default=None,
        description="Optional environment variables injected into the container.",
    )

    # ------------------------------------------------------------------
    # Field validators
    # ------------------------------------------------------------------

    @field_validator("image")
    @classmethod
    def validate_docker_image(cls, value: str) -> str:
        """
        Validate that the image has a recognizable Docker format.

        Accepted patterns (non-exhaustive):
          - nginx
          - nginx:alpine
          - nginx:1.27-alpine
          - registry.example.com/org/app:v1.2.3
          - ghcr.io/owner/repo:sha-abc1234
        """
        # Regex: [registry/][organization/]name[:tag]
        # The name can include letters, numbers, dashes and dots.
        # Tag is optional.
        docker_image_pattern = re.compile(
            r'^'
            r'(?:'                              # optional registry
            r'[a-zA-Z0-9]'
            r'[a-zA-Z0-9.\-_]*'
            r'(?::[0-9]+)?'                    # registry port
            r'/'
            r')?'
            r'(?:[a-z0-9.\-_]+/)*'             # optional namespace(s)
            r'[a-z0-9.\-_]+'                   # image name (required)
            r'(?::[a-zA-Z0-9.\-_]+)?'          # optional tag
            r'(?:@sha256:[a-fA-F0-9]{64})?'    # optional sha digest
            r'$'
        )
        if not docker_image_pattern.match(value):
            raise ValueError(
                f"'{value}' is not a valid Docker image name. "
                "Valid examples: 'nginx:alpine', 'registry.io/org/app:v1'."
            )
        return value

    @field_validator("application_name")
    @classmethod
    def validate_app_name(cls, value: str) -> str:
        """
        Validate that the name is compatible with Docker container names.
        Allows letters, numbers, dashes and underscores only.
        """
        if not re.match(r'^[a-zA-Z0-9][a-zA-Z0-9_\-]*$', value):
            raise ValueError(
                f"'{value}' is not a valid application name. "
                "Only letters, numbers, dashes (-) and underscores (_) are allowed. "
                "Must start with a letter or number."
            )
        return value

    @model_validator(mode="after")
    def warn_if_no_env(self) -> "AppConfig":
        """Informational log when no environment variables are defined."""
        if self.environment is None:
            logger.debug("Configuration loaded without environment variables for '%s'.", self.application_name)
        return self


# ---------------------------------------------------------------------------
# Public load function
# ---------------------------------------------------------------------------

def load_and_validate(config_path: Path) -> AppConfig:
    """
    Read config.yaml from disk, parse with PyYAML and validate
    using the Pydantic model.

    Args:
        config_path: Path to the YAML file.

    Returns:
        Validated AppConfig instance.

    Raises:
        FileNotFoundError: If the file does not exist.
        yaml.YAMLError: If the YAML has syntax errors.
        pydantic.ValidationError: If the data does not match the schema.
    """
    if not config_path.exists():
        raise FileNotFoundError(f"Configuration file not found: {config_path}")

    raw_text = config_path.read_text(encoding="utf-8")
    raw_data = yaml.safe_load(raw_text)

    if not isinstance(raw_data, dict):
        raise ValueError(f"The YAML file must be a mapping/dictionary at the root, but got: {type(raw_data).__name__}")

    # Pydantic v2: model_validate() replaces parse_obj() from v1
    config = AppConfig.model_validate(raw_data)
    logger.info("Valid configuration loaded: app='%s', image='%s'.", config.application_name, config.image)
    return config
