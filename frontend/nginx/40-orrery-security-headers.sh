#!/bin/sh
# Writes the security headers for the console's own files (D-038, PLAN 7.2).
#
# They must equal app_policy() in backend/app/core/headers.py. The only part that
# depends on the settings is the map tile host from MAP_TILE_URL, worked out with the
# same rules as tile_source() there:
#   https://tile.openstreetmap.org/{z}/{x}/{y}.png  ->  https://tile.openstreetmap.org
#   https://{s}.tile.example.org/{z}/{x}/{y}.png    ->  https://*.tile.example.org
#   no http(s) scheme, no host, or another {placeholder} in the host  ->  nothing
# A host with characters that are unusual in host names is also left out, so the
# value can never break the nginx configuration.
# backend/tests/test_nginx_headers.py runs this script and checks its output.
set -eu

template="${ORRERY_HEADERS_TEMPLATE:-/etc/nginx/orrery/security-headers.conf.template}"
target="${ORRERY_HEADERS_FILE:-/etc/nginx/orrery/security-headers.conf}"
# Same default as MAP_TILE_URL in backend/app/core/config.py.
url="${MAP_TILE_URL:-https://tile.openstreetmap.org/{z}/{x}/{y}.png}"

tile_source() {
    case "$1" in
        [Hh][Tt][Tt][Pp]://*) scheme=http ;;
        [Hh][Tt][Tt][Pp][Ss]://*) scheme=https ;;
        *) return 0 ;;
    esac
    rest="${1#*://}"
    host="${rest%%[/?#]*}"
    host=$(printf '%s' "$host" | sed 's/{s}/*/g')
    case "$host" in
        "" | *[!-A-Za-z0-9.:@*_~%]*) return 0 ;;
    esac
    printf ' %s://%s' "$scheme" "$host"
}

tiles=$(tile_source "$url")
sed "s|@TILE_SOURCE@|${tiles}|" "$template" > "$target"
echo "orrery: map tiles allowed from:${tiles:- (none)}"
