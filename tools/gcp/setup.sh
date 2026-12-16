#!/usr/bin/env bash
# Runs on the server (as root), called by deploy.sh. Safe to run again: it updates.
#   setup.sh HOSTNAME [OLD_HOSTNAME]     e.g. batchwiselab.com 34-75-1-2.sslip.io
# With a domain, www. and the old address send people on to HOSTNAME.
set -euo pipefail
HOST=${1:?usage: setup.sh HOSTNAME [OLD_HOSTNAME]}
OLD_HOST=${2:-$HOST}
export DEBIAN_FRONTEND=noninteractive

echo "Installing Python and Caddy (the https front door)..."
apt-get update -qq
apt-get install -y -qq python3-venv caddy >/dev/null

# a user of its own, with no login and no home outside its data folder
id leopardos >/dev/null 2>&1 || useradd --system --home-dir /var/lib/leopardos --create-home \
  --shell /usr/sbin/nologin leopardos

echo "Unpacking BatchwiseLab..."
rm -rf /opt/leopardos/app.new
mkdir -p /opt/leopardos/app.new
tar -xzf /tmp/leopardos.tar.gz -C /opt/leopardos/app.new
rm -rf /opt/leopardos/app
mv /opt/leopardos/app.new /opt/leopardos/app
[ -x /opt/leopardos/venv/bin/python ] || python3 -m venv /opt/leopardos/venv
/opt/leopardos/venv/bin/pip install -q --disable-pip-version-check -r /opt/leopardos/app/requirements.txt
install -o leopardos -g leopardos -m 600 /tmp/leopardos-password.json /var/lib/leopardos/password.json
rm -f /tmp/leopardos.tar.gz /tmp/leopardos-password.json

cat > /etc/systemd/system/leopardos.service <<EOF
[Unit]
Description=BatchwiseLab (pretend shop)
After=network-online.target
Wants=network-online.target

[Service]
User=leopardos
Group=leopardos
WorkingDirectory=/var/lib/leopardos
ExecStart=/opt/leopardos/venv/bin/python /opt/leopardos/app/etsy_web.py --demo \
  --demo-folder /var/lib/leopardos/demo --password-file /var/lib/leopardos/password.json \
  --public-host $HOST --port 8095 --no-browser
Restart=always
RestartSec=2
NoNewPrivileges=yes
PrivateTmp=yes
ProtectSystem=strict
ProtectHome=yes
ReadWritePaths=/var/lib/leopardos

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/caddy/Caddyfile <<EOF
$HOST {
	encode gzip
	header Strict-Transport-Security "max-age=31536000"
	reverse_proxy 127.0.0.1:8095
}
EOF
if [ "$OLD_HOST" != "$HOST" ]; then
  cat >> /etc/caddy/Caddyfile <<EOF

www.$HOST, $OLD_HOST {
	redir https://$HOST{uri}
}
EOF
fi

systemctl daemon-reload
systemctl enable --now leopardos >/dev/null
systemctl restart leopardos
systemctl enable --now caddy >/dev/null
systemctl reload caddy || systemctl restart caddy

echo "Waiting for BatchwiseLab to answer..."
for _ in $(seq 30); do
  curl -fsS -o /dev/null -H "Host: $HOST" http://127.0.0.1:8095/login && break
  sleep 1
done
systemctl --no-pager --lines=5 status leopardos | head -12
echo "BatchwiseLab is up at https://$HOST/"
