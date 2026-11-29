#!/usr/bin/env bash
# The HTTPS certificate (Let's Encrypt, HTTP-01 through the webroot volume), made and renewed by the certbot container.
# Run on the server in the repository folder (see OPERATIONS.md, "HTTPS"):
#   deploy/certificate.sh issue --staging   a test certificate (not trusted by browsers, no rate-limit risk)
#   deploy/certificate.sh issue             the real certificate (replaces the test one)
#   deploy/certificate.sh dry-run           the renewal process against the test server, nothing is kept
#   deploy/certificate.sh renew             what cron runs every day: renews when fewer than 30 days remain, reloads nginx, pings
#   deploy/certificate.sh status            the certificates and their end dates
# The proxy must be in acme.conf or tls.conf mode with port 80 published, or the challenge fails. No e-mail address is given to
# Let's Encrypt (no expiry mails: the daily renewal ping and the outside monitor of the end date are the alarms).
set -euo pipefail
cd "$(dirname "$0")/.."
[ "$(id -u)" = 0 ] || exec sudo "$0" "$@"

set -a; . ./.env; set +a
DOMAIN="${PUBLIC_HOST:-droit.hongmingfang.fr}"
VERSION=$(sed -n 1p .deploy-state)
compose() { env CODE_VERSION="$VERSION" docker compose -f compose.server.yaml "$@"; }
certbot() { compose run --rm -T certbot "$@"; }  # -T: no terminal (cron, ssh without one)
ping_url() { [ -z "${CERT_PING_URL:-}" ] || curl -fsS -m 10 --retry 3 -o /dev/null "$CERT_PING_URL$1" || true; }

issue() {
    local extra=(--force-renewal)  # a real certificate replaces the test one; without a lineage the flag changes nothing
    [ "${1:-}" != "--staging" ] || extra=(--staging --force-renewal)
    certbot certonly --webroot -w /var/www/certbot -d "$DOMAIN" --cert-name "$DOMAIN" --non-interactive --agree-tos \
        --register-unsafely-without-email "${extra[@]}"
}

renew() {
    certbot renew --quiet
    compose exec -T proxy nginx -s reload </dev/null || true  # picks up a renewed certificate; a proxy that is not running is no failure
}

case "${1:-}" in
    issue) issue "${2:-}" ;;
    dry-run) certbot renew --dry-run ;;
    renew) ping_url /start; if renew; then ping_url ""; else ping_url /fail; exit 1; fi ;;
    status) certbot certificates ;;
    *) echo "usage: deploy/certificate.sh issue [--staging] | dry-run | renew | status" >&2; exit 2 ;;
esac
