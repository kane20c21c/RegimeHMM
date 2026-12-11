#!/bin/zsh
# 시장 읽기 메일 — launchd 가 5분마다 부른다. 보낼지 말지는 regimehmm/reading/settings.toml [send] 가 정한다.
# 수동: scripts/run_reading.sh --dry-run   (보내지 않고 output/reading/ 에 html 만)
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR/.." || exit 1
PY="${PYTHON:-python3}"
if [[ "$1" == "--dry-run" ]]; then
  exec "$PY" -m regimehmm.reading mail --dry-run
fi
exec "$PY" -m regimehmm.reading mail --scheduled "$@"
