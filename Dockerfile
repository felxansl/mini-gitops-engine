# =============================================================
# Dockerfile — Mini GitOps Engine
# Strategy: Multi-stage build for minimal final image.
# Security: non-root user, no secrets left in layers.
# =============================================================

# ─────────────────────────────────────────────────────────────
# STAGE 1: "builder" — install dependencies with pip into a venv
# ─────────────────────────────────────────────────────────────
FROM python:3.13-slim AS builder

# Prevent interactive prompts during apt execution
ENV DEBIAN_FRONTEND=noninteractive

# Install system dependencies required to compile packages
# (GitPython needs git; some Python packages require gcc)
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
        gcc \
        libffi-dev \
    && rm -rf /var/lib/apt/lists/*

# Create an isolated virtualenv in /opt/venv
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"

# Copy only the dependencies file first (cached layer)
COPY requirements.txt /tmp/requirements.txt

# Install dependencies inside the venv
# --no-cache-dir → does not store pip cache (smaller image size)
RUN pip install --upgrade pip \
 && pip install --no-cache-dir -r /tmp/requirements.txt


# ─────────────────────────────────────────────────────────────
# STAGE 2: "runtime" — clean and minimal final image
# ─────────────────────────────────────────────────────────────
FROM python:3.13-slim AS runtime

# Image metadata (OCI label spec)
LABEL org.opencontainers.image.title="Mini GitOps Engine"
LABEL org.opencontainers.image.description="Dynamic deployment orchestrator based on GitOps"
LABEL org.opencontainers.image.source="https://github.com/your-user/mini-gitops-engine"

ENV DEBIAN_FRONTEND=noninteractive

# Install ONLY what is strictly required at runtime
# git: required by GitPython to execute git commands
RUN apt-get update && apt-get install -y --no-install-recommends \
        git \
    && rm -rf /var/lib/apt/lists/*

# ── Security: create unprivileged user and group ──────────────
# UID/GID 1001 is a standard convention to prevent host collisions
RUN groupadd --gid 1001 gitops \
 && useradd --uid 1001 --gid gitops --shell /bin/bash --create-home gitops

# Copy the virtualenv from the builder stage
COPY --from=builder /opt/venv /opt/venv

# Copy application source code
WORKDIR /app
COPY src/ ./src/

# Ensure the gitops user owns the app directory 
# and the path where the remote repository will be cloned
RUN mkdir -p /app/repo \
 && chown -R gitops:gitops /app

# Activate the virtualenv inside the runtime PATH
ENV PATH="/opt/venv/bin:$PATH"

# Environment variable to prevent Python from writing .pyc / __pycache__
ENV PYTHONDONTWRITEBYTECODE=1
# Environment variable for unbuffered logs (crucial for Docker logs and CI/CD)
ENV PYTHONUNBUFFERED=1

# ── Switch to non-root user ───────────────────────────────────
USER gitops

# ─────────────────────────────────────────────────────────────
# Usage Instructions:
#
# BUILD:
#   docker build -t mini-gitops-engine:latest .
#
# RUN (mount the Docker socket so the engine can manage 
# containers on the host):
#
#   docker run --rm \
#     -v /var/run/docker.sock:/var/run/docker.sock \
#     mini-gitops-engine:latest \
#     https://github.com/your-user/your-repo.git \
#     --interval 30 \
#     --branch main
#
# SECURITY NOTE: Mounting /var/run/docker.sock grants privileges
# equivalent to root on the host. Consider using Docker-in-Docker (DinD)
# or a more restrictive solution in critical production environments.
# ─────────────────────────────────────────────────────────────

ENTRYPOINT ["python", "-m", "src.main"]