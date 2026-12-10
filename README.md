# Tropical Greenhouse Platform

A multi-container backend and infrastructure simulation project built to demonstrate practical DevOps, container orchestration, state/telemetry persistence, and deployment automation on AWS EC2.

## Architecture Overview

```text
Client (HTTP :80)
  |
  v
Nginx (1.27-alpine) --> Reverse Proxy (/health, /telemetry, /history, /reset)
  |
  v
FastAPI Simulator (Python 3.12)
  +--> Redis (7-alpine, AOF enabled)     --> Real-time simulation state & actuator triggers
  +--> PostgreSQL (16-alpine, named vol) --> Historical telemetry snapshots (telemetry_logs)
```

## Core Components

- **Reverse Proxy (`nginx`):** Exposes port `80` externally and proxies requests to internal service `sim:8000` over Docker network `greenhouse-net`.
- **Simulation API (`sim`):** FastAPI service simulating a 24-hour tropical greenhouse cycle across seasons (`winter` / `summer`) with automated actuators.
- **State Store (`redis`):** Persists current simulation state under `greenhouse:sim:state` with Append-Only File (`--appendonly yes`).
- **Historical Database (`postgres`):** Stores timestamped telemetry snapshots in `telemetry_logs` with named volume `greenhouse_pgdata`.
- **Infrastructure & Deployment (`terraform/` + `scripts/deploy.sh`):** Provisions AWS EC2 (`t3.micro`) and network rules via Terraform, and automates deployment, status checks, and teardown (`--down`, `--destroy`).

## Hardening & Resource Management (`t3.micro`)

- **Environment-based Secrets:** `.env.example` defines required variables; `.env` is excluded via `.gitignore` and stored on the target host with `0600` permissions.
- **Memory Limits:** Explicit container memory caps (`128m` for `nginx` and `redis`, `256m` for `sim` and `postgres`) prevent Out-Of-Memory (OOM) issues on a `1 GB` RAM instance.
- **Network Isolation:** Only port `80` (and SSH `22` in the security group) is exposed externally; `redis` and `postgres` communicate strictly on the internal `greenhouse-net` network.

## Usage & Lifecycle

### Provision & Deploy

```bash
terraform -chdir=terraform apply -auto-approve
./scripts/deploy.sh
```

### Teardown (Cost Control)

```bash
# Stop containers on EC2
./scripts/deploy.sh --down

# Destroy AWS infrastructure via Terraform
./scripts/deploy.sh --destroy
```

### Verify Endpoints

```bash
curl -s "http://<EC2_PUBLIC_IP>/health"
curl -s "http://<EC2_PUBLIC_IP>/telemetry?hours=1"
curl -s "http://<EC2_PUBLIC_IP>/history?limit=10"
curl -s -X POST "http://<EC2_PUBLIC_IP>/reset?season=winter&season_days=1&auto_rotate=true"
```

## Key Engineering Trade-offs (Interview Notes)

- **Why memory limits on `t3.micro`?** Running four containers alongside the OS on ~1 GB RAM requires predictable memory ceilings so a single spike in Python/Postgres does not trigger OOM kills across the host.
- **Why both Redis and PostgreSQL?** Redis provides low-latency mutable simulation state with AOF persistence across container restarts, while PostgreSQL stores structured time-series telemetry snapshots for historical queries.

## Current Limitations & Next Improvements

- HTTP only (no TLS/HTTPS termination yet).
- No authentication or rate limiting on public endpoints.
- No automated off-host backups or centralized metrics/log aggregation (e.g., Prometheus/Grafana) yet.
