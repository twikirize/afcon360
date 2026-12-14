#!/bin/sh
# Deployment/runtime support: generate an optional canonical-host redirect.
#
# Generate an optional canonical-host redirect at container start. It is fully
# configuration-driven: when CANONICAL_HOST / CANONICAL_ALT_HOSTS are unset the
# snippet is removed and nginx behaves exactly as before. No host is hardcoded.
#
# CANONICAL_HOST     target host, without scheme, e.g. www.example.com
# CANONICAL_ALT_HOSTS  space-separated hosts to redirect to CANONICAL_HOST
#                      e.g. example.com
#
# The generated block listens on the same HTTP port as the app server block and
# is selected ahead of the catch-all server_name _ when the Host matches.

set -eu

conf="/etc/nginx/conf.d/canonical-redirect.conf"

if [ -z "${CANONICAL_HOST:-}" ] || [ -z "${CANONICAL_ALT_HOSTS:-}" ]; then
    rm -f "$conf"
    exit 0
fi

host_re='^[A-Za-z0-9.-]+$'
for token in $CANONICAL_HOST $CANONICAL_ALT_HOSTS; do
    if ! printf '%s' "$token" | grep -Eq "$host_re"; then
        echo "canonical-redirect: invalid host token '$token'" >&2
        rm -f "$conf"
        exit 1
    fi
done

for token in $CANONICAL_ALT_HOSTS; do
    if [ "$token" = "$CANONICAL_HOST" ]; then
        echo "canonical-redirect: alt host must differ from CANONICAL_HOST" >&2
        rm -f "$conf"
        exit 1
    fi
done

cat > "$conf" <<EOF
server {
    listen 80;
    server_name ${CANONICAL_ALT_HOSTS};
    return 301 https://${CANONICAL_HOST}\$request_uri;
}
EOF

echo "canonical-redirect: ${CANONICAL_ALT_HOSTS} -> https://${CANONICAL_HOST}"
