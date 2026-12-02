#!/usr/bin/env bash
# The daily look during the soft launch (OPERATIONS.md, "Day to day"): the facts on one screen, read only.
# On the server, in the repository folder: deploy/daily.sh   (from a laptop: ssh SERVER 'cd legal-rag && deploy/daily.sh')
# No question text is printed: the summaries hold counts only.
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"

VERSION=$(sed -n 1p .deploy-state)
compose() { env CODE_VERSION="$VERSION" docker compose -f compose.server.yaml "$@"; }
in_app() { compose exec -T app "$@" </dev/null 2>&1 | grep -v "^W11\|NOTE" || true; }

echo "== version $VERSION; containers"
compose ps --format '{{.Service}}: {{.Status}}'
echo "== health (asked inside the app)"
in_app python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=5).read().decode())"
echo "== the service today (spending against the cap, per-visitor limits)"
in_app legalrag service status
echo "== the last 24 hours (counts, no text)"
in_app legalrag traces summary --days 1
echo "== page loads per day (no addresses; '/' = home page incl. crawlers, '/examples' = a browser ran the page script)"
compose exec -T proxy sh -c 'awk "\$3 == 200 { n[\$1 \" \" \$2]++ } END { for (k in n) print k, n[k] }" /var/log/nginx/pages.log 2>/dev/null | sort | tail -8' </dev/null || true
echo "== certificate that visitors get"
deploy/certificate.sh check 2>&1 | grep -v "^ Container" || true
echo "== the last backup copies"
deploy/backup.sh snapshots 2>&1 | tail -4
echo "== disk and memory"
df -h / | tail -1 | awk '{print "disk used: " $5 " of " $2}'
free -m | sed -n 2p | awk '{print "memory: " $3 " MB used of " $2 " MB"}'
