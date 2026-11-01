#!/usr/bin/env bash
# 새 Oracle Cloud 서버(Ubuntu 24.04)를 처음 한 번 설정한다. 여러 번 실행해도 안전하다.
# 사용법: bash setup.sh 도메인   (예: bash setup.sh hwaseong-tennis.duckdns.org)
set -euo pipefail

DOMAIN=${1:?"사용법: bash setup.sh 도메인 (예: hwaseong-tennis.duckdns.org)"}
REPO_URL=${REPO_URL:-https://github.com/KangDongJoon/hwaseong-tennis.git}
APP_DIR=/srv/hwaseong-tennis
ENV_FILE=/etc/hwaseong-tennis.env

echo "== 1. 시간대: 로그와 백업 시각을 한국 시간으로 본다"
sudo timedatectl set-timezone Asia/Seoul

echo "== 2. 스왑 2GB: 메모리 1GB 서버에서 npm 빌드가 죽지 않게"
if ! sudo swapon --show | grep -q /swapfile; then
  sudo fallocate -l 2G /swapfile
  sudo chmod 600 /swapfile
  sudo mkswap /swapfile
  sudo swapon /swapfile
  grep -q '^/swapfile' /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
fi

echo "== 3. 패키지: Python 3.13, Node 20, Caddy, sqlite3"
sudo apt-get update
sudo apt-get install -y software-properties-common git curl sqlite3 \
  debian-keyring debian-archive-keyring apt-transport-https netfilter-persistent
# Ubuntu 24.04 기본은 Python 3.12라서 개발 환경과 같은 3.13을 deadsnakes에서 받는다.
sudo add-apt-repository -y ppa:deadsnakes/ppa
sudo apt-get install -y python3.13 python3.13-venv
if ! command -v node >/dev/null || [ "$(node -v | cut -d. -f1 | tr -d v)" -lt 20 ]; then
  curl -fsSL https://deb.nodesource.com/setup_20.x | sudo -E bash -
  sudo apt-get install -y nodejs
fi
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | sudo gpg --batch --yes --dearmor -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    | sudo tee /etc/apt/sources.list.d/caddy-stable.list >/dev/null
  sudo apt-get update
  sudo apt-get install -y caddy
fi

echo "== 4. 방화벽: Oracle Ubuntu 이미지는 iptables가 22번 외에는 막는다. 80·443을 REJECT 규칙 앞에 연다"
for port in 80 443; do
  if ! sudo iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null; then
    line=$(sudo iptables -L INPUT --line-numbers | awk '/REJECT/ {print $1; exit}')
    sudo iptables -I INPUT "${line:-1}" -p tcp --dport "$port" -m state --state NEW -j ACCEPT
  fi
done
sudo netfilter-persistent save

echo "== 5. 코드 받기: $APP_DIR"
sudo mkdir -p "$APP_DIR" /srv/backups
sudo chown "$USER:$USER" "$APP_DIR" /srv/backups
[ -d "$APP_DIR/.git" ] || git clone "$REPO_URL" "$APP_DIR"
cd "$APP_DIR/backend"
[ -d .venv ] || python3.13 -m venv .venv
.venv/bin/pip install -q -r requirements.txt

echo "== 6. 비밀 키: $ENV_FILE (이미 있으면 그대로 둔다. 키를 바꾸면 기존 알림을 못 쓴다)"
if [ ! -f "$ENV_FILE" ]; then
  .venv/bin/python "$APP_DIR/deploy/gen_keys.py" | sudo tee "$ENV_FILE" >/dev/null
  sudo chmod 600 "$ENV_FILE"
fi

echo "== 7. 백엔드 서비스(systemd)와 Caddy 설정"
sudo cp "$APP_DIR/deploy/hwaseong-tennis.service" /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable hwaseong-tennis
sed "s/__DOMAIN__/$DOMAIN/" "$APP_DIR/deploy/Caddyfile" | sudo tee /etc/caddy/Caddyfile >/dev/null

echo "== 8. 빌드하고 시작"
bash "$APP_DIR/deploy/deploy.sh"
sudo systemctl reload caddy

echo "== 9. 매일 새벽 4시 DB 백업"
chmod +x "$APP_DIR/deploy/backup.sh"
( crontab -l 2>/dev/null | grep -v deploy/backup.sh; echo "0 4 * * * $APP_DIR/deploy/backup.sh" ) | crontab -

echo
echo "완료. 다음을 확인하세요."
echo "  1) sudo nano $ENV_FILE 에서 VAPID_SUBJECT를 실제 이메일로 바꾸고: sudo systemctl restart hwaseong-tennis"
echo "  2) 브라우저에서 https://$DOMAIN"
echo "  3) 로그: journalctl -u hwaseong-tennis -f"
