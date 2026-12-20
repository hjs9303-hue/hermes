#!/usr/bin/env bash
# ---------------------------------------------------------------
# 자동 설정 스크립트 – 폰에서 복사해서 터미널에 붙여넣기만 하면
#   * Docker 권한 부여
#   * docker-compose.yml 포트 수정 (webapp:5000, dockge:8080)
#   * Docker Compose 실행
#   * Cloudflare 터널 생성 및 실행 (필요 시 로그인 안내)
# ---------------------------------------------------------------
set -euo pipefail

# 1️⃣ 현재 사용자를 docker 그룹에 추가 (다음 로그인/새 쉘에서 적용)
if ! groups | grep -qw docker; then
  echo "[1] Adding user $(whoami) to docker group..."
  sudo usermod -aG docker $(whoami)
  echo "   → 그룹 추가 완료. 새 셸을 열거나 'newgrp docker' 로 적용하세요."
else
  echo "[1] User already in docker group."
fi

# 2️⃣ Docker socket 권한 (필요 시) – 보안에 주의
if [[ ! -w /var/run/docker.sock ]]; then
  echo "[2] Making docker socket world-writable (temporary)"
  sudo chmod 666 /var/run/docker.sock || true
fi

# 3️⃣ docker-compose.yml 포트 수정
COMPOSE_FILE="/home/fred9303/docker-compose.yml"
if grep -q "webapp:" "$COMPOSE_FILE"; then
  echo "[3] Fixing port mapping in $COMPOSE_FILE"
  # 웹앱 포트 5000:5000, dockge 포트 8080:80
  sed -i -e '/webapp:/,+10 s/- "[0-9]*:[0-9]*"/- "5000:5000"/' \
         -e '/dockge:/,+10 s/- "[0-9]*:[0-9]*"/- "8080:80"/' "$COMPOSE_FILE"
else
  echo "[3] docker-compose.yml not found or missing services. Skipping."
fi

# 4️⃣ Docker Compose 재시작
echo "[4] Bringing down any existing stack..."
 docker compose down || true

echo "[4] Starting stack in detached mode..."
 docker compose up -d

# 5️⃣ 컨테이너 상태 확인 (5초 정도 대기 후)
echo "[5] Waiting 5 seconds for containers to become healthy..."
 sleep 5
 docker compose ps

# 6️⃣ Cloudflare 터널 설정 안내
echo "[6] Cloudflare 터널 설정 단계 (한 번만 수행하면 됩니다)"
if ! command -v cloudflared >/dev/null 2>&1; then
  echo "   cloudflared 명령이 설치돼 있지 않습니다. 아래 명령으로 설치하세요:"
  echo "   sudo wget -O /usr/local/bin/cloudflared https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
  echo "   sudo chmod +x /usr/local/bin/cloudflared"
else
  echo "   cloudflared 가 설치되어 있습니다."
  # 로그인 (이미 로그인 되어 있으면 스킵)
  if ! cloudflared tunnel list | grep -q grants-app; then
    echo "   - 로그인 중 (브라우저가 열립니다)"
    cloudflared tunnel login
    echo "   - 터널 생성 (이미 존재한다면 건너뛰세요)"
    cloudflared tunnel create grants-app || true
    # config.yml 자동 생성 (필요한 경우)
    mkdir -p ~/.cloudflared
    cat > ~/.cloudflared/config.yml <<'EOF'
    tunnel: $(cloudflared tunnel list | grep grants-app | awk '{print $1}')
    credentials-file: /home/$(whoami)/.cloudflared/$(cloudflared tunnel list | grep grants-app | awk '{print $1}').json
    ingress:
      - hostname: grants-applied-tuesday-sitting.trycloudflare.com
        service: http://webapp:5000
      - service: http_status:404
    EOF
    echo "   - 터널 실행 (백그라운드)"
    docker compose up -d cloudflared
  else
    echo "   - 이미 터널이 존재합니다. 서비스 재시작 중..."
    docker compose restart cloudflared
  fi
fi

echo "---------------------------------------------------------------"
echo "설정이 완료되었습니다."
echo "  * 웹앱: http://<서버 IP>:5000"
echo "  * Dockge UI: http://<서버 IP>:8080"
echo "  * Cloudflare 공개 URL: https://grants-applied-tuesday-sitting.trycloudflare.com"
echo "---------------------------------------------------------------"
