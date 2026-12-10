#!/usr/bin/env bash
# ==============================================================================
# ADAVIS Platform - GxP Regulatory Database Restore Script
# Compliant with US FDA 21 CFR Part 11 & EU Annex 11 Disaster Recovery Mandate
# ==============================================================================
set -euo pipefail

if [ "$#" -lt 1 ]; then
    echo "Usage: $0 <path-to-adavis_backup_TIMESTAMP.archive.gz> [--skip-checksum]" >&2
    exit 1
fi

BACKUP_FILE="$1"
SKIP_CHECKSUM="${2:-}"

if [ ! -f "${BACKUP_FILE}" ]; then
    echo "[!] Error: Backup file '${BACKUP_FILE}' not found." >&2
    exit 1
fi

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
TARGET_DB="${MONGO_DATABASE:-adavis_platform}"
CHECKSUM_FILE="${BACKUP_FILE}.sha256"

echo "======================================================================"
echo " Starting ADAVIS GxP Database Restore"
echo " Time:       $(date -Iseconds)"
echo " Source:     ${BACKUP_FILE}"
echo " Container:  ${CONTAINER_NAME}"
echo "======================================================================"

# Verify Cryptographic SHA-256 Checksum
if [ -f "${CHECKSUM_FILE}" ] && [ "${SKIP_CHECKSUM}" != "--skip-checksum" ]; then
    echo "--> Verifying SHA-256 cryptographic integrity..."
    EXPECTED_HASH="$(cat "${CHECKSUM_FILE}" | tr -d '[:space:]')"
    ACTUAL_HASH="$(sha256sum "${BACKUP_FILE}" | awk '{print $1}')"

    if [ "${EXPECTED_HASH}" != "${ACTUAL_HASH}" ]; then
        echo "[!] CRITICAL ERROR: Cryptographic SHA-256 checksum mismatch!" >&2
        echo "    Expected: ${EXPECTED_HASH}" >&2
        echo "    Actual:   ${ACTUAL_HASH}" >&2
        echo "    Aborting restore to prevent corruption or unauthorized alteration." >&2
        exit 1
    fi
    echo "[✓] SHA-256 Checksum Validated: ${ACTUAL_HASH}"
else
    echo "[!] Warning: Checksum verification skipped or checksum file not found."
fi

# Execute mongorestore via container stdin stream
echo "--> Restoring database collections (with --drop)..."
cat "${BACKUP_FILE}" | ${DOCKER_CMD} exec -i "${CONTAINER_NAME}" mongorestore \
    -u "${MONGO_USER}" \
    -p "${MONGO_PASS}" \
    --authenticationDatabase "${AUTH_DB}" \
    --archive \
    --gzip \
    --drop

echo "======================================================================"
echo " Restore Completed Successfully."
echo " Verifying collection counts in ${TARGET_DB}:"
${DOCKER_CMD} exec -i "${CONTAINER_NAME}" mongosh \
    -u "${MONGO_USER}" \
    -p "${MONGO_PASS}" \
    --authenticationDatabase "${AUTH_DB}" \
    "${TARGET_DB}" \
    --eval '
      print("  - Users:             " + db.mdm_user_profiles.countDocuments());
      print("  - Batches:           " + db.iiot_batch_summary.countDocuments());
      print("  - Workflow History:  " + db.iiot_workflow_action_history.countDocuments());
      print("  - Audit Trail:       " + db.iiot_workflow_audit_trail.countDocuments());
      print("  - DMS Documents:     " + db.dms_documents.countDocuments());
    '
echo "======================================================================"
