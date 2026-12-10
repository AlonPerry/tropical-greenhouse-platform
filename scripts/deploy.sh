#!/usr/bin/env bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
TERRAFORM_DIR="$PROJECT_DIR/terraform"
SSH_KEY="$HOME/.ssh/tropical-greenhouse-key.pem"
EC2_HOST="ubuntu@51.17.85.108"
REMOTE_DIR="/opt/tropical-greenhouse"
HEALTH_URL="http://51.17.85.108/health"

usage() {
  cat <<'USAGE'
Usage:
  ./scripts/deploy.sh              Deploy or update the stack on EC2
  ./scripts/deploy.sh --down       Stop containers on EC2 (keeps EC2 & state)
  ./scripts/deploy.sh --destroy    Stop containers (if reachable) and run terraform destroy
USAGE
}

down_remote() {
  echo "[1/1] Stopping Docker Compose stack on EC2 ($EC2_HOST)..."
  ssh -i "$SSH_KEY" -o ConnectTimeout=10 -o StrictHostKeyChecking=accept-new "$EC2_HOST" \
    "if [ -d '$REMOTE_DIR' ]; then cd '$REMOTE_DIR' && sudo docker compose down; else echo 'Remote dir not found, nothing to stop.'; fi"
  echo "Remote stack stopped."
}

destroy_infra() {
  if [ -f "$SSH_KEY" ] && [ -d "$TERRAFORM_DIR" ]; then
    echo "[1/2] Attempting graceful container shutdown before terraform destroy..."
    ssh -i "$SSH_KEY" -o ConnectTimeout=5 -o StrictHostKeyChecking=accept-new "$EC2_HOST" \
      "if [ -d '$REMOTE_DIR' ]; then cd '$REMOTE_DIR' && sudo docker compose down; fi" 2>/dev/null || true
  fi

  echo "[2/2] Destroying AWS infrastructure via Terraform..."
  terraform -chdir="$TERRAFORM_DIR" destroy -auto-approve
  echo "Infrastructure destroyed."
}

deploy_stack() {
  echo "[1/3] Syncing app, nginx, config, and environment to EC2..."
  ssh -i "$SSH_KEY" -o StrictHostKeyChecking=accept-new "$EC2_HOST" "sudo mkdir -p $REMOTE_DIR && sudo chown -R ubuntu:ubuntu $REMOTE_DIR"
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

  echo "[2/3] Ensuring Docker & Compose are installed, then building and starting containers..."
  ssh -i "$SSH_KEY" "$EC2_HOST" "
    if ! command -v docker >/dev/null 2>&1; then
      sudo apt-get update -y && sudo apt-get install -y docker.io docker-compose-v2 && sudo systemctl enable --now docker
    fi &&
    cd $REMOTE_DIR && sudo docker compose up -d --build
  "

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
}

case "${1:-}" in
  "")
    deploy_stack
    ;;
  --down|down)
    down_remote
    ;;
  --destroy|destroy)
    destroy_infra
    ;;
  -h|--help|help)
    usage
    ;;
  *)
    echo "Unknown option: $1" >&2
    usage
    exit 1
    ;;
esac
