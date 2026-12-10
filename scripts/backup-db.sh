#!/usr/bin/env bash
# ==============================================================================
# ADAVIS Platform - GxP Regulatory Database Backup Script
# Compliant with US FDA 21 CFR Part 11 & EU Annex 11 Disaster Recovery Mandate
# ==============================================================================
set -euo pipefail

BACKUP_ROOT="${BACKUP_ROOT:-./backups/mongodb}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"
TIMESTAMP="$(date +"%Y%m%d_%H%M%S")"
BACKUP_DIR="${BACKUP_ROOT}"
BACKUP_FILE="${BACKUP_DIR}/adavis_backup_${TIMESTAMP}.archive.gz"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"

mkdir -p "${BACKUP_DIR}"

# Detect Docker vs Podman
if command -v podman &>/dev/null && podman ps -q &>/dev/null; then
    DOCKER_CMD="podman"
elif command -v docker &>/dev/null; then
    DOCKER_CMD="docker"
else
    echo "[!] Error: Neither Podman nor Docker is available." >&2
    exit 1
fi

# Detect MongoDB container
CONTAINER_NAME="$(${DOCKER_CMD} ps --filter "name=adavis-mongo" --format "{{.Names}}" | head -n 1)"
if [ -z "${CONTAINER_NAME}" ]; then
    echo "[!] Error: No running MongoDB container found (checked 'adavis-mongo')." >&2
    exit 1
fi

MONGO_USER="${MONGO_ADMIN_USER:-admin}"
MONGO_PASS="${MONGO_ADMIN_PASSWORD:-Admin123!}"
AUTH_DB="${MONGO_AUTH_DB:-admin}"

echo "======================================================================"
echo " Starting ADAVIS GxP Database Backup"
echo " Time:       $(date -Iseconds)"
echo " Container:  ${CONTAINER_NAME}"
echo " Destination: ${BACKUP_FILE}"
echo "======================================================================"

# Execute mongodump via container stdin/stdout stream to avoid container permission conflicts
${DOCKER_CMD} exec -i "${CONTAINER_NAME}" mongodump \
    -u "${MONGO_USER}" \
    -p "${MONGO_PASS}" \
    --authenticationDatabase "${AUTH_DB}" \
    --archive \
    --gzip > "${BACKUP_FILE}"

if [ ! -s "${BACKUP_FILE}" ]; then
    echo "[!] Error: Backup file is empty or failed to generate." >&2
    rm -f "${BACKUP_FILE}"
    exit 1
fi

# Compute Cryptographic SHA-256 Checksum for Data Integrity
sha256sum "${BACKUP_FILE}" | awk '{print $1}' > "${CHECKSUM_FILE}"
BACKUP_HASH="$(cat "${CHECKSUM_FILE}")"
FILE_SIZE="$(du -h "${BACKUP_FILE}" | cut -f1)"

echo "[✓] Backup successfully created:"
echo "    File:     ${BACKUP_FILE} (${FILE_SIZE})"
echo "    SHA-256:  ${BACKUP_HASH}"

# Clean up backups older than RETENTION_DAYS
echo "--> Purging backups older than ${RETENTION_DAYS} days..."
find "${BACKUP_DIR}" -name "adavis_backup_*.archive.gz*" -mtime +"${RETENTION_DAYS}" -exec rm -f {} +

echo "======================================================================"
echo " Backup Completed Successfully."
echo "======================================================================"
