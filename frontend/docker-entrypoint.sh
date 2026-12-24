#!/bin/sh
: "${OIDC_ISSUER_URL:?OIDC_ISSUER_URL is required}"
: "${OIDC_CLIENT_ID:?OIDC_CLIENT_ID is required}"
: "${OIDC_REDIRECT_URI:?OIDC_REDIRECT_URI is required}"

# Safely escape a value for embedding in a JS string literal.
# Strips characters that could break out of the string: \, ", newlines.
_escape_js() {
  printf '%s' "$1" | tr -d '\\\n\r"'
}

# Prints the origin of an acceptable address, or fails. Only an https origin is
# taken, here and in nginx/40-frame-src.sh.
# frontend/src/auth/config.ts takes the same and, for development, http on this
# machine.
https_origin() {
  # First the characters: this also refuses line breaks, which grep would not see
  case "$1" in *[!A-Za-z0-9.:/-]*) return 1 ;; *) ;; esac
  label='[a-z0-9]([a-z0-9-]*[a-z0-9])?'
  origin=$(printf '%s\n' "${1%/}" | tr 'A-Z' 'a-z')
  printf '%s\n' "$origin" |
    grep -Eq "^https://$label(\.$label)*(:[1-9][0-9]{0,4})?\$" || return 1
  port=${origin##*:}
  case "$port" in //*) ;; *) [ "$port" -le 65535 ] || return 1 ;; esac
  printf '%s' "$origin"
}

CELESTE_ORIGIN=""
if [ -n "${CELESTE_URL:-}" ] && ! CELESTE_ORIGIN=$(https_origin "$CELESTE_URL"); then
  echo "CELESTE_URL is not valid. Use only the https address of Céleste, such as https://celeste.example.com, with no path." >&2
  exit 1
fi

AVIZO_ORIGIN=""
if [ -n "${AVIZO_URL:-}" ] && ! AVIZO_ORIGIN=$(https_origin "$AVIZO_URL"); then
  echo "AVIZO_URL is not valid. Use only the https address of Avizo, such as https://avizo.example.com, with no path." >&2
  exit 1
fi

VAPID_PUBLIC_KEY_SAFE=$(_escape_js "${VAPID_PUBLIC_KEY:-}")

OIDC_ISSUER_URL_SAFE=$(_escape_js "${OIDC_ISSUER_URL}")
OIDC_CLIENT_ID_SAFE=$(_escape_js "${OIDC_CLIENT_ID}")
OIDC_REDIRECT_URI_SAFE=$(_escape_js "${OIDC_REDIRECT_URI}")
CELESTE_URL_SAFE=$(_escape_js "${CELESTE_ORIGIN}")
AVIZO_URL_SAFE=$(_escape_js "${AVIZO_ORIGIN}")

cat > /usr/share/nginx/html/config.js <<EOF
window.__NESTO_CONFIG__ = {
  OIDC_AUTHORITY: "${OIDC_ISSUER_URL_SAFE}",
  OIDC_CLIENT_ID: "${OIDC_CLIENT_ID_SAFE}",
  OIDC_REDIRECT_URI: "${OIDC_REDIRECT_URI_SAFE}",
  VAPID_PUBLIC_KEY: "${VAPID_PUBLIC_KEY_SAFE}",
  CELESTE_URL: "${CELESTE_URL_SAFE}",
  AVIZO_URL: "${AVIZO_URL_SAFE}"
};
EOF
exec nginx -g "daemon off;"
