#!/bin/sh
# Run by the image's own entrypoint before nginx starts. Writes the one part of
# the Content-Security-Policy that depends on the deployment: what may be shown
# in a frame. That is Céleste's page (CELESTE_URL), or nothing.
#
# Failing here stops the container. If this file is ever skipped, nginx does not
# start either, because nginx.conf uses the variable set below.
set -eu

# Prints the origin of an acceptable address, or fails. Only an https origin is
# taken, here and in frontend/docker-entrypoint.sh.
# frontend/src/auth/config.ts takes the same and, for development, http on this
# machine.
celeste_origin() {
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

frame_src="'none'"
if [ -n "${CELESTE_URL:-}" ] && ! frame_src=$(celeste_origin "$CELESTE_URL"); then
  echo "CELESTE_URL is not valid. Use only the https address of Céleste, such as https://celeste.example.com, with no path." >&2
  exit 1
fi

cat > /etc/nginx/conf.d/01-celeste-frame.conf <<EOF
# Written at container start by 40-celeste-frame.sh
map "" \$celeste_frame_src {
    default "$frame_src";
}
EOF
