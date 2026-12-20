#!/bin/sh
set -e

mkdir -p /app/data

if [ "$(id -u)" = "0" ] && command -v setpriv >/dev/null 2>&1; then
  chown -R scenaria:scenaria /app/data
  exec setpriv --reuid=scenaria --regid=scenaria --clear-groups "$@"
fi

exec "$@"
