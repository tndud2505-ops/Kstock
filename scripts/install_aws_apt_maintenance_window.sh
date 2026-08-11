#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SYSTEMD_ROOT="${KIWOM_SYSTEMD_ROOT:-/etc/systemd/system}"

if [[ "${EUID}" -ne 0 ]]; then
  echo "run as root: sudo $0" >&2
  exit 2
fi

for unit in apt-daily.service apt-daily-upgrade.service; do
  if systemctl is-active --quiet "${unit}"; then
    echo "refusing to reschedule while ${unit} is active" >&2
    exit 3
  fi
done

install_drop_in() {
  local timer="$1"
  local source="$2"
  local target_dir="${SYSTEMD_ROOT}/${timer}.d"
  install -d -m 0755 "${target_dir}"
  install -m 0644 "${source}" "${target_dir}/kiwom-market-window.conf"
}

install_drop_in \
  "apt-daily.timer" \
  "${ROOT}/deployment/systemd/kiwom-apt-daily.timer.conf"
install_drop_in \
  "apt-daily-upgrade.timer" \
  "${ROOT}/deployment/systemd/kiwom-apt-daily-upgrade.timer.conf"

systemctl daemon-reload
systemctl restart apt-daily.timer apt-daily-upgrade.timer
systemctl is-active --quiet apt-daily.timer
systemctl is-active --quiet apt-daily-upgrade.timer
systemctl list-timers apt-daily.timer apt-daily-upgrade.timer --no-pager
