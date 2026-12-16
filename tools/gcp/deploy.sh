#!/usr/bin/env bash
# Put BatchwiseLab on a Google Cloud e2-micro (the free-tier size), with https and a password,
# so you can use it from your phone anywhere. Runs the pretend shop for now.
#
#   tools/gcp/deploy.sh PROJECT_ID              # first time: makes the server; later: updates it
#   GCP_ACCOUNT=you@gmail.com tools/gcp/deploy.sh PROJECT_ID
#
# It deploys the last commit (git archive HEAD), never uncommitted files or your
# config.json / tokens.json. The password is asked for once and only its salted
# hash is sent to the server (kept in ~/.config/leopardos/password.json here).
#
# Free tier: one e2-micro in us-east1, us-central1 or us-west1 with a standard
# persistent disk of up to 30 GB. Google may bill the public IP address
# separately (about $3.65 a month), so check your billing report.
set -euo pipefail

PROJECT=${1:?usage: tools/gcp/deploy.sh PROJECT_ID}
REGION=${REGION:-us-east1}
ZONE=${ZONE:-us-east1-b}
VM=leopardos
HERE=$(cd "$(dirname "$0")" && pwd)
REPO=$(cd "$HERE/../.." && pwd)
DOMAIN=${DOMAIN-batchwiselab.com}   # DOMAIN= (empty) uses the free sslip.io address instead
PASSWORD_FILE=${PASSWORD_FILE:-$HOME/.config/leopardos/password.json}
G=(gcloud --project="$PROJECT" --quiet ${GCP_ACCOUNT:+--account="$GCP_ACCOUNT"})

say() { printf '\n== %s\n' "$*"; }

say "Checking the password"
if [ ! -f "$PASSWORD_FILE" ]; then
  PY="$REPO/.venv/bin/python"; [ -x "$PY" ] || PY=python3
  "$PY" "$REPO/etsy_web.py" --set-password --password-file "$PASSWORD_FILE"
fi

say "Turning on Compute Engine (first time takes a minute)"
"${G[@]}" services enable compute.googleapis.com

say "Reserving a fixed public address"
if ! "${G[@]}" compute addresses describe "$VM-ip" --region="$REGION" >/dev/null 2>&1; then
  "${G[@]}" compute addresses create "$VM-ip" --region="$REGION" --network-tier=PREMIUM
fi
IP=$("${G[@]}" compute addresses describe "$VM-ip" --region="$REGION" --format='value(address)')
OLD_HOST="${IP//./-}.sslip.io"   # a free name that points at the IP; works without a domain
HOST=${DOMAIN:-$OLD_HOST}
if [ "$HOST" != "$OLD_HOST" ]; then
  # Moving before the domain points here would leave no working address, so check first.
  FOUND=$(dig +short A "$HOST" @1.1.1.1 | tr '\n' ' ')
  if [ "$FOUND" != "$IP " ]; then
    echo "$HOST doesn't point at this server yet. It needs one A record: $IP"
    echo "It points at: ${FOUND:-nothing}. In Cloudflare, use DNS only (the grey cloud)."
    echo "Nothing was changed on the server. Fix the record, wait a few minutes and try again."
    exit 1
  fi
fi

say "Opening the web ports (80 for the certificate, 443 for https)"
if ! "${G[@]}" compute firewall-rules describe "$VM-web" >/dev/null 2>&1; then
  "${G[@]}" compute firewall-rules create "$VM-web" --allow=tcp:80,tcp:443 --target-tags="$VM" \
    --description="BatchwiseLab https"
fi

say "Making the server (e2-micro, Debian 12, 20 GB standard disk)"
if ! "${G[@]}" compute instances describe "$VM" --zone="$ZONE" >/dev/null 2>&1; then
  "${G[@]}" compute instances create "$VM" --zone="$ZONE" --machine-type=e2-micro \
    --image-family=debian-12 --image-project=debian-cloud \
    --boot-disk-size=20GB --boot-disk-type=pd-standard \
    --address="$IP" --tags="$VM" --shielded-secure-boot --shielded-vtpm --shielded-integrity-monitoring
  echo "Waiting for it to start..."
  for _ in $(seq 30); do
    "${G[@]}" compute ssh "$VM" --zone="$ZONE" --command=true >/dev/null 2>&1 && break
    sleep 5
  done
fi

say "Copying BatchwiseLab (last commit) to the server"
TAR=$(mktemp -t leopardos).tar.gz
git -C "$REPO" archive --format=tar.gz -o "$TAR" HEAD
"${G[@]}" compute scp --zone="$ZONE" "$TAR" "$VM:/tmp/leopardos.tar.gz"
"${G[@]}" compute scp --zone="$ZONE" "$PASSWORD_FILE" "$VM:/tmp/leopardos-password.json"
"${G[@]}" compute scp --zone="$ZONE" "$HERE/setup.sh" "$VM:/tmp/leopardos-setup.sh"
rm -f "$TAR"

say "Setting it up on the server"
"${G[@]}" compute ssh "$VM" --zone="$ZONE" --command="sudo bash /tmp/leopardos-setup.sh '$HOST' '$OLD_HOST'"

say "Done"
echo "Open https://$HOST/ on your phone, log on, then Share > Add to Home Screen."
