#!/bin/sh
# avalon-mini-mujina service, started by rcS: settings, mujina-ui and a
# supervised mujina-minerd. The hashboard PSU is switched off whenever
# mujina-minerd is not running.

APP=/mntapp/mujina
CONF=/data/mujina
ENV=$CONF/mujina.env
LOG=/var/log/mujina-minerd.log
P="i2ctransfer -f -y 0"

mkdir -p "$CONF" /var/log

psu_off() {
	for i in 1 2 3 4 5 6 7 8 9 10; do
		$P w2@0x2c 0x02 0x00 2>/dev/null
		sleep 0.3
		[ "$($P w1@0x2c 0x02 r1 2>/dev/null)" = 0x00 ] && return 0
	done
	echo "$(date) WARNING: PSU did not confirm off" >> "$LOG"
}

# First boot: take the pool from the stock firmware's settings, so a
# converted miner keeps mining where it did.
json_field() {
	grep -o "\"$1\" *: *\"[^\"]*\"" "$2" 2>/dev/null | head -1 | sed 's/^[^:]*: *"//; s/"$//'
}
quote() {
	printf "'%s'" "$(printf '%s' "$1" | sed "s/'/'\\\\''/g")"
}
if [ ! -f "$ENV" ]; then
	cg=/data/userconfig/cgminer.conf
	url=$(json_field url $cg)
	user=$(json_field user $cg)
	pass=$(json_field pass $cg)
	[ -n "$url" ] || url=stratum+tcp://pool.256foundation.org:3333
	{
		echo "# avalon-mini-mujina settings, read when mujina-minerd starts."
		echo "# Created from the stock pool settings on first boot."
		echo "MUJINA_POOL_URL=$(quote "$url")"
		echo "MUJINA_POOL_USER=$(quote "$user")"
		echo "MUJINA_POOL_PASS=$(quote "${pass:-x}")"
	} > "$ENV.tmp" && mv "$ENV.tmp" "$ENV" && sync
	echo "$(date) created $ENV (pool $url)" >> "$LOG"
fi

# Defaults for settings missing from the file (first boot, or an upgrade
# that added settings).
default() { grep -q "^$1=" "$ENV" || echo "$1='$2'" >> "$ENV"; }
default MUJINA_MINI3_MODE mining
default MUJINA_MINI3_FREQ 300
default MUJINA_MINI3_VOLTAGE 2100
default MUJINA_MINI3_HEATER_TARGET 21
default MUJINA_MINI3_HEATER_MAX_FREQ 450
default MUJINA_MINI3_HEATER_MIN_FREQ 150
default MUJINA_MINI3_BRIGHTNESS 10
default MUJINA_MINI3_PAGE_SECONDS 8
sync

# Web UI on port 80.
(
	while true; do
		MUJINA_UI_LISTEN=0.0.0.0:80 MUJINA_UI_LOG_PATH="$LOG" "$APP/bin/mujina-ui" > /dev/null 2>&1
		sleep 5
	done
) &

# Keep the log (on tmpfs) under about 4 MB.
(
	while true; do
		sleep 600
		if [ "$(wc -c < "$LOG")" -gt 4000000 ]; then
			tail -c 1000000 "$LOG" > "$LOG.tmp" && cat "$LOG.tmp" > "$LOG" && rm -f "$LOG.tmp"
		fi
	done
) &

# mujina-minerd, restarted with back-off; PSU off between runs.
backoff=5
while true; do
	echo "$(date) avalon-mini-mujina $(cat "$APP/VERSION" 2>/dev/null): starting mujina-minerd" >> "$LOG"
	started=$(date +%s)
	(
		set -a
		. "$ENV"
		set +a
		export MUJINA_BOARD=avalon-mini3 MUJINA_USB_DISABLE=1 MUJINA_SETTINGS_FILE="$ENV"
		exec "$APP/bin/mujina-minerd"
	) >> "$LOG" 2>&1
	rc=$?
	psu_off
	if [ $rc -eq 0 ]; then
		# Clean exit (e.g. settings changed through the API): restart now.
		echo "$(date) mujina-minerd exited cleanly; restarting" >> "$LOG"
		backoff=5
		sleep 2
		continue
	fi
	[ $(( $(date +%s) - started )) -gt 600 ] && backoff=5
	echo "$(date) mujina-minerd exited ($rc); restarting in ${backoff}s" >> "$LOG"
	sleep $backoff
	[ $backoff -lt 300 ] && backoff=$((backoff * 2))
done
