#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SSH_KEY="$HOME/.ssh/tropical-greenhouse-key.pem"
EC2_HOST="ubuntu@51.84.230.210"
REMOTE_DIR="/opt/tropical-greenhouse"
HEALTH_URL="http://51.84.230.210/health"

echo "[1/3] Syncing app, nginx, config, and environment to EC2..."
ssh -i "$SSH_KEY" "$EC2_HOST" "mkdir -p $REMOTE_DIR"
scp -i "$SSH_KEY" -r "$PROJECT_DIR/app" "$PROJECT_DIR/nginx" "$PROJECT_DIR/docker-compose.yml" "$PROJECT_DIR/.env.example" "$EC2_HOST:$REMOTE_DIR/"

if [ -f "$PROJECT_DIR/.env" ]; then
  scp -i "$SSH_KEY" "$PROJECT_DIR/.env" "$EC2_HOST:$REMOTE_DIR/.env"
fi

ssh -i "$SSH_KEY" "$EC2_HOST" "
  cd $REMOTE_DIR && \
  if [ ! -f .env ]; then
    RAND_PASS=\$(openssl rand -hex 16)
    sed \"s/^POSTGRES_PASSWORD=.*/POSTGRES_PASSWORD=\${RAND_PASS}/\" .env.example > .env
  fi && \
  chmod 600 .env
"

echo "[2/3] Building and starting containers via Docker Compose..."
ssh -i "$SSH_KEY" "$EC2_HOST" "cd $REMOTE_DIR && sudo docker compose up -d --build"

echo "[3/3] Waiting for service health check..."
for i in $(seq 1 15); do
  if curl -sf "$HEALTH_URL" >/dev/null; then
    echo "Deploy succeeded! Current /health:"
    curl -s "$HEALTH_URL" && echo ""
    exit 0
  fi
  sleep 1
done

echo "Service did not respond in time; checking container logs:"
ssh -i "$SSH_KEY" "$EC2_HOST" "cd $REMOTE_DIR && sudo docker compose ps && sudo docker compose logs --tail 30"
exit 1
