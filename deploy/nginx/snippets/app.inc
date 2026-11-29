location / {
    proxy_pass http://app:8000;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    # Replaces any value the visitor sent: the app trusts this header (CLIENT_IP_HEADER).
    proxy_set_header X-Real-IP $remote_addr;
    proxy_read_timeout 120s;
}
