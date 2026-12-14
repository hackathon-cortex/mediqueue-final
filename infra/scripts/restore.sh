#!/usr/bin/env bash
set -euo pipefail

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file_inside_backups_dir>"
  exit 1
fi

BACKUP_FILE="$1"
echo "[HMS Restore] Restoring PostgreSQL database from ${BACKUP_FILE}..."
docker compose -f docker-compose.prod.yml exec -T postgres \
  pg_restore -U "${POSTGRES_USER:-hms_user}" -d "${POSTGRES_DB:-hms_db}" --clean --if-exists "/backups/$(basename "${BACKUP_FILE}")"

echo "[HMS Restore] Completed."
