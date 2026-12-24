#!/bin/sh
# Run by the image's own entrypoint before nginx starts. Writes the one part of
# the Content-Security-Policy that depends on the deployment: what may be shown
# in a frame. That is Céleste's page (CELESTE_URL), Avizo's bell (AVIZO_URL),
# both, or nothing.
#
# Failing here stops the container. If this file is ever skipped, nginx does not
# start either, because nginx.conf uses the variable set below.
set -eu

# Prints the origin of an acceptable address, or fails. Only an https origin is
# taken, here and in frontend/docker-entrypoint.sh.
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

frame_src=""
# name, address, example
allow() {
  [ -n "$2" ] || return 0
  if ! found=$(https_origin "$2"); then
    echo "$1 is not valid. Use only the https address, such as $3, with no path." >&2
    exit 1
  fi
  frame_src="${frame_src:+$frame_src }$found"
}
allow CELESTE_URL "${CELESTE_URL:-}" https://celeste.example.com
allow AVIZO_URL "${AVIZO_URL:-}" https://avizo.example.com

cat > /etc/nginx/conf.d/01-frame-src.conf <<EOF2
# Written at container start by 40-frame-src.sh
map "" \$frame_src {
    default "${frame_src:-'none'}";
}
EOF2
