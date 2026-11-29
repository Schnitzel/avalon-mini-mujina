#!/bin/bash
# Print a sorted manifest: path type mode uid gid size link-target sha256
cd "$1"
find . -mindepth 1 | LC_ALL=C sort | while read -r p; do
  t=$(stat -c '%F|%a|%u|%g' "$p")
  if [ -L "$p" ]; then extra="-> $(readlink "$p")"
  elif [ -f "$p" ]; then extra="$(stat -c %s "$p") $(sha256sum < "$p" | cut -c1-16)"
  else extra=""; fi
  echo "$p $t $extra"
done
