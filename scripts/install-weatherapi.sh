#!/usr/bin/env bash
# Remove the legacy weatherdash unit and install weatherapi.service.
# Run on the station as root. Does not restart the collector.
# Writes WW_API_TOKEN in /etc/environment when that value is empty.
#
# Usage:
#   sudo ./scripts/install-weatherapi.sh
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
UNIT_NAME="weatherapi.service"
OLD_UNIT="weatherdash.service"
UNIT_SRC="${ROOT}/systemd/${UNIT_NAME}"
UNIT_DEST="/etc/systemd/system/${UNIT_NAME}"
ENV_FILE="/etc/environment"
API_TOKEN=""

OLD_PATHS=(
  "/etc/systemd/system/${OLD_UNIT}"
  "/usr/lib/systemd/system/${OLD_UNIT}"
  "/lib/systemd/system/${OLD_UNIT}"
)

die() {
  echo "ERROR: $*" >&2
  exit 1
}

usage() {
  cat <<EOF
Usage: sudo ./scripts/install-weatherapi.sh

Stop and disable ${OLD_UNIT}, remove its unit file, and install
${UNIT_NAME} from this checkout.

The collector (weatherwatch.service) is left running.
When WW_API_TOKEN in /etc/environment is empty, a token is written there.
Copy that value to tec-desktop as STATION_API_TOKEN.
EOF
}

check_no_args() {
  if [[ $# -eq 0 ]]; then
    return 0
  fi
  if [[ $# -eq 1 && ( "${1}" == "-h" || "${1}" == "--help" ) ]]; then
    usage
    exit 0
  fi
  usage >&2
  exit 1
}

need_root() {
  [[ "${EUID}" -eq 0 ]] || die "run as root"
}

require_unit() {
  [[ -f "${UNIT_SRC}" ]] || die "missing unit: ${UNIT_SRC}"
}

stop_dash() {
  if systemctl cat "${OLD_UNIT}" >/dev/null 2>&1; then
    echo "Stopping and disabling ${OLD_UNIT}"
    systemctl disable --now "${OLD_UNIT}" || true
  else
    echo "${OLD_UNIT} is not installed"
  fi
  systemctl reset-failed "${OLD_UNIT}" >/dev/null 2>&1 || true
}

remove_dash_files() {
  local path

  for path in "${OLD_PATHS[@]}"; do
    if [[ -e "${path}" || -L "${path}" ]]; then
      echo "Removing ${path}"
      rm -f "${path}"
    fi
  done
  if [[ -d "/etc/systemd/system/${OLD_UNIT}.d" ]]; then
    echo "Removing /etc/systemd/system/${OLD_UNIT}.d"
    rm -rf "/etc/systemd/system/${OLD_UNIT}.d"
  fi
}

current_token() {
  [[ -f "${ENV_FILE}" ]] || return 0
  awk -F= '
    /^[[:space:]]*#/ { next }
    $1 ~ /^[[:space:]]*WW_API_TOKEN$/ {
      val = substr($0, index($0, "=") + 1)
    }
    END { printf "%s", val }
  ' "${ENV_FILE}"
}

unquote() {
  local value="$1"
  value="${value#"${value%%[![:space:]]*}"}"
  value="${value%"${value##*[![:space:]]}"}"
  if [[ "${value}" == \"*\" || "${value}" == \'*\' ]]; then
    value="${value:1:${#value}-2}"
  fi
  printf '%s' "${value}"
}

ensure_token() {
  local existing=""
  existing="$(unquote "$(current_token)")"
  if [[ -n "${existing}" ]]; then
    API_TOKEN="${existing}"
    echo "WW_API_TOKEN is already set in ${ENV_FILE}"
    return 0
  fi
  command -v openssl >/dev/null 2>&1 || die "openssl is required to create WW_API_TOKEN"
  API_TOKEN="$(openssl rand -hex 32)"
  local tmp
  tmp="$(mktemp)"
  if [[ -f "${ENV_FILE}" ]]; then
    grep -vE '^[[:space:]]*WW_API_TOKEN=' "${ENV_FILE}" >"${tmp}" || true
    if [[ -s "${tmp}" && -n "$(tail -c 1 "${tmp}")" ]]; then
      printf '\n' >>"${tmp}"
    fi
  fi
  printf 'WW_API_TOKEN=%s\n' "${API_TOKEN}" >>"${tmp}"
  install -m 644 "${tmp}" "${ENV_FILE}"
  rm -f "${tmp}"
  echo "Wrote WW_API_TOKEN to ${ENV_FILE}"
}

install_api() {
  echo "Installing ${UNIT_DEST}"
  install -m 644 "${UNIT_SRC}" "${UNIT_DEST}"
  systemctl daemon-reload
  systemctl enable "${UNIT_NAME}"
  systemctl restart "${UNIT_NAME}"
  systemctl --no-pager --full status "${UNIT_NAME}"
}

main() {
  check_no_args "$@"
  need_root
  require_unit
  stop_dash
  remove_dash_files
  ensure_token
  install_api
  echo
  echo "${OLD_UNIT} removed. ${UNIT_NAME} is enabled."
  echo "Set this value on tec-desktop as STATION_API_TOKEN:"
  echo "${API_TOKEN}"
}

if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
  main "$@"
fi
