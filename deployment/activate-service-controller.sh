#!/usr/bin/env bash
# Explicit, separate cloud activation. Run only after deploying R6.1 and testing source.
set -euo pipefail
umask 077
ROOT=/root/streamvolt
RUNTIME=/root/streamvolt-runtime
STATE="$RUNTIME/service-control"
SUP=/usr/bin/supervisorctl
DISCORD=/etc/supervisor/conf.d/streamvolt-discord.conf
CONTROLLER=/etc/supervisor/conf.d/streamvolt-controller.conf
RECOVERY="$RUNTIME/recover-services.sh"
export PGSSLMODE=verify-full PGSSLROOTCERT=/root/.postgresql/streamvolt-test-db.crt

[[ "${1:-}" == --activate && $# == 1 && "$(id -u)" == 0 ]] || {
    echo "Run as root on the deployed Altare host with --activate."; exit 1; }
cd "$ROOT"
test -z "$(git status --porcelain)"
test -x "$SUP"
test -x /usr/bin/curl
test -f "$DISCORD"
test -f "$RECOVERY"
test -f "$PGSSLROOTCERT"
test ! -e "$CONTROLLER"
test ! -e "$STATE"
grep -Fq 'for SERVICE in streamvolt-backend streamvolt-nginx streamvolt-tunnel streamvolt-discord; do' "$RECOVERY"
# Serialize against the existing provider recovery script, if it uses recovery.lock.
exec 9>"$RUNTIME/recovery.lock"
flock -n 9 || { echo "Existing recovery in progress; retry later."; exit 1; }
for svc in streamvolt-backend streamvolt-nginx streamvolt-tunnel streamvolt-discord; do
    "$SUP" status "$svc" | grep -Eq "^$svc[[:space:]]+RUNNING"
done
/usr/bin/curl -fsS --max-time 15 https://streamvolt.dpdns.org/api/ready >/dev/null
BACKUP="$RUNTIME/pre-service-controller-$(date +%Y%m%d-%H%M%S)"
mkdir -m 700 "$BACKUP"
cp -p "$ROOT/.env" "$BACKUP/.env"
cp -p "$DISCORD" "$BACKUP/discord.conf"
cp -p "$RECOVERY" "$BACKUP/recover-services.sh"
git rev-parse HEAD > "$BACKUP/commit.txt"
echo "Activation backup: $BACKUP"
rollback() {
    trap - EXIT
    set +e
    "$SUP" stop streamvolt-controller >/dev/null 2>&1
    rm -f -- "$CONTROLLER"
    cp -p "$BACKUP/discord.conf" "$DISCORD"
    cp -p "$BACKUP/recover-services.sh" "$RECOVERY"
    cp -p "$BACKUP/.env" "$ROOT/.env"
    "$SUP" reread
    "$SUP" update streamvolt-controller streamvolt-discord
    "$SUP" start streamvolt-discord || true
    "$SUP" restart streamvolt-backend
    echo "Activation failed. Config restoration attempted. Keep $BACKUP and check all services via SSH."
    echo "Controller state retained for inspection; do not delete until reviewed."
}
trap 'status=$?; if (( status != 0 )); then rollback; fi; exit "$status"' EXIT
trap 'exit 130' INT TERM

"$ROOT/.venv/bin/python" -m backend.app.services.service_controller --initialize
"$ROOT/.venv/bin/python" - <<'PY'
from pathlib import Path
import os
import re
import tempfile
from backend.app.core.config import get_settings
s = get_settings()
assert s.APP_ENV == 'production'
origin = s.dashboard_url()
assert origin == 'https://streamvolt.dpdns.org'
state = Path('/root/streamvolt-runtime/service-control/public-origin')
state.write_text(origin + '\n')
state.chmod(0o600)
p = Path('.env')
lines = [line for line in p.read_text().splitlines()
         if not re.match(r'^\s*(?:export\s+)?SERVICE_MANAGEMENT_ENABLED\s*=', line)]
lines.append('SERVICE_MANAGEMENT_ENABLED=true')
fd, temp = tempfile.mkstemp(dir=p.parent, prefix='.env.controller-')
with os.fdopen(fd, 'w') as f:
    f.write('\n'.join(lines) + '\n')
os.replace(temp,p)
PY
"$ROOT/.venv/bin/python" -m deployment.service_preflight

# Supervisor cannot re-start intentionally held Discord on boot. Controller owns
# its desired state, while Supervisor still recovers unexpected running exits.
"$ROOT/.venv/bin/python" - <<'PY'
from pathlib import Path
p = Path('/etc/supervisor/conf.d/streamvolt-discord.conf')
s = p.read_text()
assert s.count('[program:streamvolt-discord]') == 1
assert s.count('autostart=true') == 1
p.write_text(s.replace('autostart=true','autostart=false'))
PY
cat > "$CONTROLLER" <<'EOF'
[program:streamvolt-controller]
directory=/root/streamvolt
command=/root/streamvolt/.venv/bin/python -m backend.app.services.service_controller --worker
environment=PGSSLMODE="verify-full",PGSSLROOTCERT="/root/.postgresql/streamvolt-test-db.crt",PYTHONUNBUFFERED="1"
autostart=true
autorestart=true
startsecs=3
startretries=3
stopsignal=TERM
stopwaitsecs=10
stopasgroup=true
killasgroup=true
redirect_stderr=true
stdout_logfile=/root/streamvolt-runtime/service-controller.log
stdout_logfile_maxbytes=2MB
stdout_logfile_backups=2
EOF
chmod 600 "$CONTROLLER"
# Preserve the existing five-minute script's Supervisor bootstrap, locking,
# and readiness logic. Only replace the exact, previously observed service loop.
# Refuse activation if the actual script differs from that known shape.
"$ROOT/.venv/bin/python" - <<'PYRECOVERY'
from pathlib import Path
import re
p = Path('/root/streamvolt-runtime/recover-services.sh')
s = p.read_text()
old = 'for SERVICE in streamvolt-backend streamvolt-nginx streamvolt-tunnel streamvolt-discord; do'
assert s.count(old) == 1
remaining = s.replace(old, '')
assert not re.search(r'\bstreamvolt-(?:backend|nginx|tunnel|discord)\b', remaining)
q = p.with_name(p.name + '.new')
with q.open('x') as f:
    f.write(s.replace(old, 'for SERVICE in streamvolt-controller; do'))
q.chmod(0o700)
PYRECOVERY
bash -n "$RECOVERY.new"
mv -f "$RECOVERY.new" "$RECOVERY"
"$SUP" reread
"$SUP" update streamvolt-discord
"$SUP" update streamvolt-controller
"$SUP" restart streamvolt-backend

# Initial synchronization/recovery may take a minute. Do not mark success
# merely because the Supervisor process has a PID.
for attempt in {1..36}; do
    if "$ROOT/.venv/bin/python" - <<'PY'
from backend.app.services.service_controller import snapshot
s=snapshot()
assert s['available'] and s['discord_desired']
o=s['snapshot']
assert all(o.get(k) for k in ('backend_ready','private_ready','public_ready'))
assert all(r['state']=='RUNNING' for r in o['services'].values())
PY
    then
        "$SUP" status
        echo "Controller activation and observed readiness: PASS"
        echo "Protected rollback checkpoint: $BACKUP"
        trap - EXIT INT TERM
        exit 0
    fi
    sleep 5
done
echo "Controller did not report all required services ready."
exit 1
