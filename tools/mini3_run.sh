#!/bin/bash
# Run a shell command on the Mini 3 serial console (via console.py's FIFO)
# and print its output. Usage: mini3_run.sh 'cmd' [timeout_s]
L=$(dirname "$0")/../captures/console.log; F=/tmp/mini3.fifo
n=$(($(wc -c < "$L" | tr -d ' ') + 1)); tag="__done_$RANDOM$RANDOM"
printf '%s; echo %s\r' "$1" "$tag" > "$F"
for i in $(seq $((${2:-10} * 4))); do tail -c +$n "$L" | grep -q "^$tag" && break; sleep 0.25; done
tail -c +$n "$L" | tr -d '\r' | sed "/^$tag/q"
