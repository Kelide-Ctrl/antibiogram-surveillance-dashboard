#!/bin/bash
set -euxo pipefail

# Update system packages
apt-get update -y
apt-get install -y --no-install-recommends \
    ca-certificates \
    curl \
    gnupg \
    git \
    lsb-release

# Install Docker official GPG key and repository
install -m 0755 -d /etc/apt/keyrings
curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
chmod a+r /etc/apt/keyrings/docker.asc

echo \
  "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu \
  $(. /etc/os-release && echo "$VERSION_CODENAME") stable" | \
  tee /etc/apt/sources.list.d/docker.list > /dev/null

apt-get update -y
apt-get install -y --no-install-recommends \
    docker-ce \
    docker-ce-cli \
    containerd.io \
    docker-buildx-plugin \
    docker-compose-plugin

systemctl enable --now docker

# Create application directory
mkdir -p /opt/antibiogram
cd /opt/antibiogram

# Pull or clone repository code and run compose stack
cat << 'EOF' > /opt/antibiogram/docker-compose.prod.yml
services:
  db:
    image: postgres:16-alpine
    container_name: antibiogram_db
    environment:
      POSTGRES_DB: antibiogram
      POSTGRES_USER: postgres
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:-antibiogram_secure_prod_password}
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U postgres -d antibiogram"]
      interval: 5s
      timeout: 5s
      retries: 5
    restart: unless-stopped

  app:
    image: ghcr.io/owner/antibiogram:latest
    container_name: antibiogram_app
    environment:
      DATABASE_URL: postgresql+psycopg://postgres:${POSTGRES_PASSWORD:-antibiogram_secure_prod_password}@db:5432/antibiogram
      APP_ENV: production
      MIN_ISOLATE_THRESHOLD: 30
      TREND_FLAG_THRESHOLD: 10.0
    ports:
      - "80:8000"
    depends_on:
      db:
        condition: service_healthy
    restart: unless-stopped

volumes:
  postgres_data:
EOF

echo "Antibiogram user-data initialization complete."
