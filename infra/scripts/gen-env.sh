#!/usr/bin/env bash
#
# gen-env.sh — генерация .env для demo-стенда secure-graphrag-platform
#
# Использование:
#   cd infra
#   ./scripts/gen-env.sh              # создать .env (если нет) или перезаписать
#   ./scripts/gen-env.sh --force      # перезаписать существующий .env
#   ./scripts/gen-env.sh --print      # только показать, не писать
#
# Что делает:
#   - генерирует криптостойкие пароли (openssl rand)
#   - JWT_SECRET — 64 hex-символа (openssl rand -hex 32)
#   - пишет infra/.env с правами 600
#   - не перезаписывает существующий .env без --force
#
# ВАЖНО: это DEMO-секреты. В production — только Vault (ADD §6.6).

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
INFRA_DIR="$(cd "${SCRIPT_DIR}/.." && pwd)"
ENV_FILE="${INFRA_DIR}/.env"

FORCE=0
PRINT_ONLY=0

for arg in "$@"; do
  case "$arg" in
    --force|-f) FORCE=1 ;;
    --print|-p) PRINT_ONLY=1 ;;
    --help|-h)
      sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "Unknown argument: $arg" >&2
      echo "Use --help for usage." >&2
      exit 1
      ;;
  esac
done

# --- проверки ---------------------------------------------------------------

if ! command -v openssl >/dev/null 2>&1; then
  echo "ERROR: openssl not found. Install: sudo apt install openssl" >&2
  exit 1
fi

if [[ -f "${ENV_FILE}" && "${FORCE}" -eq 0 && "${PRINT_ONLY}" -eq 0 ]]; then
  echo "ERROR: ${ENV_FILE} already exists." >&2
  echo "  Use --force to overwrite, or --print to preview." >&2
  exit 1
fi

# --- генерация --------------------------------------------------------------

# Пароль: 24 base64-символа, без / + = (чтобы не ломать URL/DSN)
gen_password() {
  openssl rand -base64 32 | tr -d '/+=\n' | cut -c1-24
}

# JWT_SECRET: 64 hex (256 бит)
gen_jwt_secret() {
  openssl rand -hex 32
}

# Vault dev token: 32 hex
gen_vault_token() {
  openssl rand -hex 16
}

POSTGRES_USER="sgrag"
POSTGRES_PASSWORD="$(gen_password)"
POSTGRES_DB="sgrag"

NEO4J_PASSWORD="$(gen_password)"

VAULT_ROOT_TOKEN="$(gen_vault_token)"

JWT_SECRET="$(gen_jwt_secret)"

GRAFANA_ADMIN_USER="admin"
GRAFANA_ADMIN_PASSWORD="$(gen_password)"

MODELS_DIR="./models"

# --- вывод ------------------------------------------------------------------

render_env() {
  cat <<EOF
# secure-graphrag-platform — DEMO .env
# Сгенерировано: $(date -u +"%Y-%m-%dT%H:%M:%SZ")
# Скрипт: infra/scripts/gen-env.sh
#
# ⚠️  DEMO-СЕКРЕТЫ. Не коммитить. В production — только Vault (ADD §6.6).
# ⚠️  Файл в .gitignore. Права 600.

# --- PostgreSQL ---
POSTGRES_USER=${POSTGRES_USER}
POSTGRES_PASSWORD=${POSTGRES_PASSWORD}
POSTGRES_DB=${POSTGRES_DB}

# --- Neo4j ---
NEO4J_PASSWORD=${NEO4J_PASSWORD}

# --- Vault (DEV MODE ONLY) ---
VAULT_ROOT_TOKEN=${VAULT_ROOT_TOKEN}

# --- JWT signing key (64 hex, 256 bit) ---
JWT_SECRET=${JWT_SECRET}

# --- Grafana ---
GRAFANA_ADMIN_USER=${GRAFANA_ADMIN_USER}
GRAFANA_ADMIN_PASSWORD=${GRAFANA_ADMIN_PASSWORD}

# --- Air-gapped: model weights live locally ---
MODELS_DIR=${MODELS_DIR}
EOF
}

if [[ "${PRINT_ONLY}" -eq 1 ]]; then
  render_env
  exit 0
fi

umask 077
render_env > "${ENV_FILE}"
chmod 600 "${ENV_FILE}"

echo "✅ ${ENV_FILE} создан (права 600)."
echo ""
echo "Дальше:"
echo "  cd ${INFRA_DIR}"
echo "  set -a; source .env; set +a"
echo "  make up"
echo ""
echo "Пароли сохранены в ${ENV_FILE}"