import re
from pathlib import Path

ROOT = Path(__file__).parents[2]
NGINX = ROOT / "deploy/nginx"
MODES = ("plain", "acme", "tls")


def read(name: str) -> str:
    return (NGINX / name).read_text()


def test_every_mode_includes_the_shared_limits():
    for mode in MODES:
        assert "include /etc/nginx/snippets/common.conf;" in read(f"{mode}.conf"), mode


def test_the_shared_limits_keep_visitors_addresses_out_of_the_logs_and_cap_the_request():
    common = read("snippets/common.conf")
    for line in ("server_tokens off;", "client_max_body_size 16k;", "client_body_timeout 10s;"):
        assert line in common, line


def test_the_only_access_log_counts_page_loads_and_holds_no_address_or_browser():
    common = read("snippets/common.conf")
    logs = re.findall(r"^\s*access_log\s+(.+);", common, re.MULTILINE)
    assert logs == ["/var/log/nginx/pages.log pages if=$page_load"]  # one log, and only for the two page paths
    fmt = re.search(r"log_format pages '([^']+)';", common).group(1)
    assert fmt == "$day $uri $status"  # a day, not a time; no $remote_addr, $http_user_agent, $http_referer or $args
    assert re.search(r"map \$uri \$page_load \{[^}]*/ +1;[^}]*/examples +1;[^}]*default +0;", common)
    for mode in MODES:
        assert "access_log" not in read(f"{mode}.conf"), mode  # no mode adds a log of its own
    assert "pagelog:/var/log/nginx" in (ROOT / "compose.server.yaml").read_text()  # kept across a redeploy


def test_the_proxy_replaces_the_visitor_address_header_the_app_trusts():
    assert "proxy_set_header X-Real-IP $remote_addr;" in read("snippets/app.inc")


def test_the_closed_mode_serves_the_challenge_and_nothing_else():
    conf = read("acme.conf")
    assert "/.well-known/acme-challenge/" in conf and "return 503" in conf
    assert "proxy_pass" not in conf and "app.inc" not in conf


def test_the_https_mode_redirects_to_a_fixed_host_refuses_other_names_and_sets_hsts():
    conf = read("tls.conf")
    assert re.search(r"return 301 https://[a-z0-9.\-]+\$request_uri;", conf)
    assert "$host" not in conf  # a redirect built from the visitor's Host header would be an open redirect
    assert "ssl_reject_handshake on;" in conf and "Strict-Transport-Security" in conf and "ssl_protocols TLSv1.2 TLSv1.3;" in conf


def test_the_https_mode_asks_search_engines_not_to_index_the_site_during_the_soft_launch():
    conf = read("tls.conf")
    assert 'add_header X-Robots-Tag "noindex, nofollow" always;' in conf
    assert "location = /robots.txt" in conf and "Disallow: /" in conf


def test_every_mode_listens_on_ipv6_too_because_the_compose_network_has_ipv6():
    for mode in MODES:
        assert "listen [::]:80 default_server;" in read(f"{mode}.conf"), mode
    assert "listen [::]:443 ssl;" in read("tls.conf") and "listen [::]:443 ssl default_server;" in read("tls.conf")
    compose = (ROOT / "compose.server.yaml").read_text()
    assert "enable_ipv6: true" in compose  # without it an IPv6 visitor reaches the app as the Docker gateway


def test_the_compose_file_is_private_and_plain_by_default_and_certbot_never_starts_with_up():
    compose = (ROOT / "compose.server.yaml").read_text()
    assert "${NGINX_CONF:-./deploy/nginx/plain.conf}" in compose
    assert '"${HTTPS_PORT:-127.0.0.1:8443}:443"' in compose
    assert 'profiles: ["tools"]' in compose
