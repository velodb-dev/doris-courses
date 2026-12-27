#!/usr/bin/env bash
# Only installed on fresh, dedicated multi-course learner hosts.
set -euo pipefail
install -d -m 0700 -o workshop -g workshop /var/lib/doris-workshop/environments
install -d -m 0755 /etc/docker/plugins
cat > /etc/systemd/system/doris-workshop-guard.socket <<'EOF'
[Unit]
Description=Course start authorization socket
Before=docker.service
[Socket]
ListenStream=/run/doris-workshop-guard.sock
SocketMode=0600
[Install]
WantedBy=sockets.target
EOF
cat > /etc/systemd/system/doris-workshop-guard.service <<'EOF'
[Unit]
Description=Course start authorization
[Service]
User=workshop
SupplementaryGroups=docker
ExecStart=/usr/bin/python3.12 -I /usr/local/lib/doris-workshop/course_guard.py
NoNewPrivileges=true
ProtectSystem=strict
PrivateTmp=true
EOF
echo 'unix:///run/doris-workshop-guard.sock' > /etc/docker/plugins/doris-workshop.spec
systemctl daemon-reload
systemctl enable --now doris-workshop-guard.socket
python3.12 - <<'PY'
from pathlib import Path
import json
config = Path('/etc/docker/daemon.json')
settings = json.loads(config.read_text()) if config.exists() else {}
plugins = settings.setdefault('authorization-plugins', [])
if 'doris-workshop' not in plugins:
    plugins.append('doris-workshop')
    tmp = config.with_suffix('.workshop')
    tmp.write_text(json.dumps(settings))
    tmp.replace(config)
PY
systemctl try-restart doris-workshop-guard.service
systemctl reload docker
for attempt in {1..15}; do
    if python3.12 -I /usr/local/lib/doris-workshop/environments.py --check; then
        exit 0
    fi
    sleep 1
done
echo 'Could not confirm the course authorization plugin' >&2
exit 1
