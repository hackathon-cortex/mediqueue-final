#!/usr/bin/env bash
set -euo pipefail

BACKUP_DIR="${BACKUP_DIR:-./backups}"
TIMESTAMP="$(date -u +%Y%m%d_%H%M%S)"
OUT_FILE="${BACKUP_DIR}/hms_pg_${TIMESTAMP}.dump"

mkdir -p "${BACKUP_DIR}"
echo "[HMS Backup] Dumping PostgreSQL database to ${OUT_FILE}..."
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_dump -U "${POSTGRES_USER:-hms_user}" -d "${POSTGRES_DB:-hms_db}" -F c -f "/backups/hms_pg_${TIMESTAMP}.dump"

echo "[HMS Backup] Archiving uploads directory..."
tar -czf "${BACKUP_DIR}/hms_uploads_${TIMESTAMP}.tar.gz" -C ./backend uploads 2>/dev/null || true

sha256sum "${OUT_FILE}" > "${OUT_FILE}.sha256"
echo "[HMS Backup] Completed cleanly: ${OUT_FILE}"
