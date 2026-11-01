#!/usr/bin/env bash
# SQLite DB를 하루 한 번 복사해 두고 14일치만 남긴다.
# 파일을 그냥 cp하면 쓰는 도중의 깨진 사본이 나올 수 있어서, sqlite3의 .backup으로 일관된 사본을 만든다.
set -euo pipefail

SRC=/srv/hwaseong-tennis/backend/data/tennis.db
DEST=/srv/backups
mkdir -p "$DEST"
sqlite3 "$SRC" ".backup '$DEST/tennis-$(date +%F).db'"
find "$DEST" -name 'tennis-*.db' -mtime +14 -delete
