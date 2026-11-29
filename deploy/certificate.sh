#!/usr/bin/env bash
# The HTTPS certificate (Let's Encrypt, HTTP-01 through the webroot volume), made and renewed by the certbot container.
# Run on the server in the repository folder (see OPERATIONS.md, "HTTPS"):
#   deploy/certificate.sh issue --staging   a test certificate (not trusted by browsers, no rate-limit risk)
#   deploy/certificate.sh issue             the real certificate (replaces the test one)
#   deploy/certificate.sh dry-run           the renewal process against the test server, nothing is kept
#   deploy/certificate.sh renew             what cron runs every day: renews when fewer than 30 days remain, reloads nginx, checks the
#                                           certificate that visitors get (fewer than 14 days left = failure), pings the heartbeat
#   deploy/certificate.sh check             only that check of the served certificate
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

MIN_DAYS=14  # fewer days left on the certificate that visitors get is a failure (the free outside monitor has no SSL check)

days_left() {  # days before the certificate served by the proxy on its published 443 expires
    local address end
    address=$(compose port proxy 443 </dev/null) && end=$(echo | openssl s_client -connect "$address" -servername "$DOMAIN" 2>/dev/null \
        | openssl x509 -noout -enddate | cut -d= -f2) && echo $(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 ))
}

check() {  # only in HTTPS mode: the other modes serve no certificate
    [ "${NGINX_CONF##*/}" = "tls.conf" ] || { echo "not in HTTPS mode: certificate not checked"; return 0; }
    local left
    left=$(days_left) || { echo "cannot read the certificate served on 443" >&2; return 1; }
    echo "certificate served to visitors: $left days left"
    [ "$left" -ge "$MIN_DAYS" ] || { echo "fewer than $MIN_DAYS days left" >&2; return 1; }
}

renew() {
    certbot renew --quiet
    compose exec -T proxy nginx -s reload </dev/null || true  # picks up a renewed certificate; a proxy that is not running is no failure
    check
}

case "${1:-}" in
    issue) issue "${2:-}" ;;
    dry-run) certbot renew --dry-run ;;
    renew) ping_url /start; if renew; then ping_url ""; else ping_url /fail; exit 1; fi ;;
    check) check ;;
    status) certbot certificates ;;
    *) echo "usage: deploy/certificate.sh issue [--staging] | dry-run | renew | check | status" >&2; exit 2 ;;
esac
