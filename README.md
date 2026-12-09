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
   +--> Redis (7-alpine, AOF enabled)        --> Real-time simulation state & actuator triggers
   +--> PostgreSQL (16-alpine, named volume) --> Historical telemetry snapshots (telemetry_logs)
Core Components
Reverse Proxy (nginx): Exposes port 80 externally and proxies requests to internal service sim:8000 over Docker network greenhouse-net.

Simulation API (sim): FastAPI service simulating a 24-hour tropical greenhouse cycle across seasons (winter / summer), daylight curves, temperature, humidity, soil moisture, and automatic actuators (shading, grow_light, heating, irrigation).

State Store (redis): Persists current simulation state under greenhouse:sim:state with Append-Only File (--appendonly yes) and named volume greenhouse-redis-data.

Historical Database (postgres): Stores timestamped telemetry snapshots in telemetry_logs with named volume greenhouse-pg-data and a container healthcheck (pg_isready).

Infrastructure & Deployment (terraform/ + scripts/deploy.sh): Provisions AWS EC2 (t3.micro) and network rules via Terraform, and deploys application updates idempotently via Docker Compose.

Hardening & Resource Management (t3.micro)
Environment-based Secrets: .env.example defines required variables; .env is excluded via .gitignore and stored on the host with restricted permissions (chmod 600).

Memory Limits: Explicit container memory caps (128m for nginx and redis, 256m for sim and postgres) reduce Out-Of-Memory (OOMKilled) risk on a 1 GB RAM t3.micro instance.

Network Isolation: Only port 80 (and SSH) is exposed externally; redis and postgres communicate strictly on the internal greenhouse-net bridge network.

Local & Remote Usage
Deploy to EC2
Bash
./scripts/deploy.sh
Verify Endpoints
Bash
curl -s [http://51.84.230.210/health](http://51.84.230.210/health)
curl -s "[http://51.84.230.210/telemetry?hours=1](http://51.84.230.210/telemetry?hours=1)"
curl -s "[http://51.84.230.210/history?limit=10](http://51.84.230.210/history?limit=10)"
curl -s -X POST "[http://51.84.230.210/reset?season=winter&season_days=1&auto_rotate=true](http://51.84.230.210/reset?season=winter&season_days=1&auto_rotate=true)"
Key Engineering Trade-offs (Interview Notes)
Why both Redis and PostgreSQL? Redis provides fast mutable state and survives container restarts via AOF, while PostgreSQL provides durable historical rows for querying/analysis (/history).

Why memory limits on t3.micro? Running four containers alongside the OS on ~1 GB RAM requires predictable memory ceilings so no single service starves the host or triggers OOMKilled.

Current limitations & next improvements: HTTP only (no TLS yet), no authentication/rate-limiting on public endpoints, and no off-instance automated DB backups yet.
