#!/usr/bin/env bash
# 서버에서 최신 코드로 갱신한다: git pull → 백엔드 의존성 → 프론트 빌드 → 백엔드 재시작.
# DB 스키마는 백엔드가 시작할 때 Alembic이 자동으로 올린다.
set -euo pipefail

APP_DIR=/srv/hwaseong-tennis
cd "$APP_DIR"
git pull --ff-only

cd "$APP_DIR/backend"
[ -d .venv ] || python3.13 -m venv .venv
.venv/bin/pip install -q -r requirements.txt

cd "$APP_DIR/frontend"
npm ci --no-audit --no-fund
npm run build

sudo systemctl restart hwaseong-tennis
sleep 3
systemctl --no-pager --lines=5 status hwaseong-tennis
