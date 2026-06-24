# 🚀 Mini GitOps Engine

> A dynamic deployment orchestrator based on GitOps, built with modern Python.

---

# What is this?

Mini GitOps Engine is a CLI application that implements the **GitOps** pattern: it monitors a configuration file stored in a remote GitHub repository and automatically reconciles the state of local Docker containers so they match the desired YAML configuration.

### Workflow

```text
GitHub (config.yaml) ──git pull──► GitWatcher ──change?──► Validator ──valid?──► Deployer ──► Docker
        ▲                                                                                         │
        └──────────────── Team updates YAML and commits ◄────────────────────────────────────────┘
```

---

# Technology Stack

| Library     | Version | Purpose                                      |
| ----------- | ------- | -------------------------------------------- |
| `pydantic`  | 2.13.4  | YAML schema validation with strict typing    |
| `GitPython` | 3.1.44  | Clone and pull remote repositories           |
| `docker`    | 7.1.0   | Official Docker SDK for container management |
| `typer`     | 0.26.7  | Modern CLI interface based on type hints     |
| `PyYAML`    | 6.0.2   | Configuration file parsing                   |

---

# Project Structure

```text
mini-gitops-engine/
├── config/
│   └── config.yaml
├── src/
│   ├── __init__.py
│   ├── validator.py
│   ├── watcher.py
│   ├── deployer.py
│   └── main.py
├── requirements.txt
├── Dockerfile
└── README.md
```

---

# Local Installation and Usage

## Prerequisites

* Python 3.13+
* Docker running locally
* Git installed

Verify installation:

```bash
python --version
docker --version
git --version
```

---

## 1. Clone and Configure the Environment

### Linux / macOS

```bash
git clone https://github.com/your-user/mini-gitops-engine.git
cd mini-gitops-engine

python -m venv .venv
source .venv/bin/activate

pip install -r requirements.txt
```

### Windows (PowerShell)

```powershell
git clone https://github.com/your-user/mini-gitops-engine.git
cd mini-gitops-engine

python -m venv .venv

.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
```

If activation is blocked:

```powershell
Set-ExecutionPolicy RemoteSigned -Scope CurrentUser
```

### Windows (CMD)

```cmd
git clone https://github.com/your-user/mini-gitops-engine.git
cd mini-gitops-engine

python -m venv .venv

.venv\Scripts\activate.bat

pip install -r requirements.txt
```

---

## 2. Prepare Your Configuration Repository on GitHub

Create a repository that stores the desired deployment state.

The engine continuously pulls this repository and reconciles Docker automatically.

### Recommended Repository Structure

Default path:

```text
config/config.yaml
```

Example:

```text
my-config-repository/
└── config/
    └── config.yaml
```

Run normally:

```bash
python -m src.main https://github.com/your-user/my-config-repository.git
```

---

### Custom Configuration Path (Optional)

The YAML file does not have to be inside `config/config.yaml`.

Example:

```text
my-config-repository/
├── environments/
│   ├── production.yaml
│   └── staging.yaml
└── README.md
```

Run:

```bash
python -m src.main \
  https://github.com/your-user/my-config-repository.git \
  --config-file environments/production.yaml
```

---

### Example `config.yaml`

```yaml
# =============================================================
# Configuration file for the Mini GitOps Engine
# Upload this to your GitHub repository.
# The engine will detect it and reconcile Docker state.
# =============================================================

application_name: "my-web-app"

image: "nginx:1.27-alpine"

port_mapping:
  container_port: 80
  host_port: 8080

environment:
  APP_ENV: "production"
  LOG_LEVEL: "info"
  MAX_WORKERS: "4"
```

---

### How Updates Work

```text
Developer
   ↓
git push
   ↓
GitHub
   ↓
Mini GitOps Engine
   ↓
git pull
   ↓
Validate YAML
   ↓
Compare desired state
   ↓
Deploy / Update
```

Example:

```bash
git add config/config.yaml
git commit -m "upgrade nginx image"
git push
```

At the next interval, the engine detects the commit and updates Docker.

---

## 3. Run the Engine

### Basic command

```bash
python -m src.main https://github.com/your-user/my-repo.git
```

### Custom configuration

Linux/macOS:

```bash
python -m src.main https://github.com/your-user/my-repo.git \
  --interval 30 \
  --branch main \
  --config-file config/config.yaml \
  --local-dir ./repo \
  --verbose
```

Windows:

```powershell
python -m src.main https://github.com/your-user/my-repo.git `
  --interval 30 `
  --branch main `
  --config-file config/config.yaml `
  --local-dir .\repo `
  --verbose
```

Show help:

```bash
python -m src.main --help
```

---

# Docker Usage

## Build the Image

```bash
docker build -t mini-gitops-engine:latest .
```

---

## Run the Container

Linux/macOS:

```bash
docker run --rm \
-v /var/run/docker.sock:/var/run/docker.sock \
mini-gitops-engine:latest \
https://github.com/your-user/my-repo.git
```

Windows:

```powershell
docker run --rm `
mini-gitops-engine:latest `
https://github.com/your-user/my-repo.git
```

> ⚠️ Mounting Docker socket grants full Docker host access.

---

## Run in Background

Linux/macOS:

```bash
docker run -d \
--name gitops-engine \
--restart unless-stopped \
-v /var/run/docker.sock:/var/run/docker.sock \
mini-gitops-engine:latest
```

Windows:

```powershell
docker run -d `
--name gitops-engine `
--restart unless-stopped `
mini-gitops-engine:latest
```

Logs:

```bash
docker logs -f gitops-engine
```

---

# Module Description

## `src/validator.py`

Validates:

* `application_name`
* `image`
* `port_mapping`
* `environment`

---

## `src/watcher.py`

Workflow:

1. Clone repository
2. Pull updates
3. Compare commit SHA
4. Detect changes

---

## `src/deployer.py`

Workflow:

1. Connect Docker
2. Find container
3. Replace if needed
4. Deploy

---

## `src/main.py`

Workflow:

1. Initialize services
2. Pull Git
3. Validate YAML
4. Reconcile Docker

---

# Engine Environment Variables

| Variable          | Description                  | Default                       |
| ----------------- | ---------------------------- | ----------------------------- |
| `DOCKER_HOST`     | Docker daemon socket         | `unix:///var/run/docker.sock` |
| `GIT_SSH_COMMAND` | SSH for private repositories | -                             |

---

# Example Session

```text
2026-06-24 10:00:00 [INFO] Remote repository detected
2026-06-24 10:00:01 [INFO] Initial synchronization
2026-06-24 10:00:03 [INFO] Container deployed

2026-06-24 10:00:20 [INFO] Change detected
2026-06-24 10:00:25 [INFO] Container updated
```
