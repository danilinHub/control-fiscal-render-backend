#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "$0")/../.." && pwd)"
SOURCE_DIR="${ROOT_DIR}/backend"
TARGET_DIR="${ROOT_DIR}/render-backend"
TEMPLATE_DIR="${SOURCE_DIR}/deploy/render"
FORCE_OVERWRITE="false"

if [[ "${1:-}" == "--force" ]]; then
  FORCE_OVERWRITE="true"
fi

if [[ -e "${TARGET_DIR}" && "${FORCE_OVERWRITE}" != "true" ]]; then
  echo "La carpeta ${TARGET_DIR} ya existe. Usa --force si quieres reemplazarla." >&2
  exit 1
fi

if [[ -e "${TARGET_DIR}" && "${FORCE_OVERWRITE}" == "true" ]]; then
  rm -rf "${TARGET_DIR}"
fi

mkdir -p "${TARGET_DIR}"
mkdir -p "${TARGET_DIR}/storage/backups"

rsync -a \
  --exclude "__pycache__" \
  --exclude "*.pyc" \
  --exclude ".DS_Store" \
  "${SOURCE_DIR}/app" \
  "${TARGET_DIR}/"

rsync -a \
  --exclude "__pycache__" \
  --exclude "*.pyc" \
  --exclude ".DS_Store" \
  "${SOURCE_DIR}/scripts" \
  "${TARGET_DIR}/"

rsync -a "${SOURCE_DIR}/sql" "${TARGET_DIR}/"

cp "${SOURCE_DIR}/pyproject.toml" "${TARGET_DIR}/pyproject.toml"
cp "${TEMPLATE_DIR}/start-render.sh" "${TARGET_DIR}/start-render.sh"
cp "${TEMPLATE_DIR}/render.yaml" "${TARGET_DIR}/render.yaml"
cp "${TEMPLATE_DIR}/.env.render.example" "${TARGET_DIR}/.env.render.example"
cp "${TEMPLATE_DIR}/.gitignore" "${TARGET_DIR}/.gitignore"
cp "${TEMPLATE_DIR}/README.md" "${TARGET_DIR}/README.md"

touch "${TARGET_DIR}/storage/backups/.keep"
chmod +x "${TARGET_DIR}/start-render.sh"

echo "Bundle listo en: ${TARGET_DIR}"
