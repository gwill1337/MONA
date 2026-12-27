#!/bin/sh
set -eu

fail() {
    echo "MONA web configuration: $1" >&2
    exit 1
}

valid_port() {
    case "$1" in ''|0*|*[!0-9]*) return 1 ;; esac
    [ "${#1}" -le 5 ] && [ "$1" -le 65535 ]
}

valid_lan_ip() {
    case "$1" in ''|*[!0-9.]*) return 1 ;; esac
    echo "$1" | awk -F. '
        NF != 4 || $1 == 0 || $1 == 127 || $1 >= 224 {exit 1}
        { for (i=1; i<=4; i++) if ($i == "" || $i ~ /^0[0-9]/ || $i > 255) exit 1 }
    '
}

valid_name() {
    case "$1" in ''|*[!A-Za-z0-9.-]*) return 1 ;; *[A-Za-z]*) ;; *) return 1 ;; esac
    echo "$1" | awk -F. '
        length > 253 {exit 1}
        { for (i=1; i<=NF; i++) if ($i == "" || length($i) > 63 || $i ~ /^-|-$/) exit 1 }
    '
}

mode=${APP_MODE:-local}
bind=${APP_BIND:-127.0.0.1}
port=${APP_PORT:-30081}
valid_port "$port" || fail "invalid APP_PORT"
export WEB_CONFIG=http
export SITE_HOST=localhost

case "$mode" in
    local)
        [ "$bind" = 127.0.0.1 ] || fail "remove APP_BIND in local mode"
        ;;
    lan|internal)
        valid_lan_ip "$bind" || fail "set APP_BIND to the host LAN IPv4 address"
        ;;
    *) fail "APP_MODE must be local, lan or internal" ;;
esac

if [ "$mode" = internal ]; then
    case "${SECURE_COOKIES:-}" in
        ''|true|True|TRUE|1) ;;
        *) fail "internal requires SECURE_COOKIES=true or unset" ;;
    esac
    tls_port=${HTTPS_PORT:-443}
    valid_port "$tls_port" || fail "invalid HTTPS_PORT"
    [ "$port" != "$tls_port" ] || fail "APP_PORT and HTTPS_PORT must differ"
    SITE_HOST=${APP_HOST:-$bind}
    [ "$SITE_HOST" = "$bind" ] || valid_name "$SITE_HOST" || fail "use APP_BIND or a local DNS name for APP_HOST"
    export HTTPS_AUTHORITY="$SITE_HOST"
    if [ "$tls_port" != 443 ]; then HTTPS_AUTHORITY="$SITE_HOST:$tls_port"; fi
    WEB_CONFIG=internal
elif [ "$mode" = lan ]; then
    echo "Warning: LAN HTTP is unencrypted. Use internal for credentials and sessions." >&2
    case "${SECURE_COOKIES:-}" in
        true|True|TRUE|1) echo "Secure cookies prevent browser login over LAN HTTP." >&2 ;;
    esac
fi

exec caddy run --config /etc/caddy/Caddyfile --adapter caddyfile
