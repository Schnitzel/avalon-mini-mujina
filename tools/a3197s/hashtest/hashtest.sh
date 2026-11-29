#!/bin/sh
# Power the Mini 3 hashboard and run hashtest. usage: hashtest.sh <freq_MHz> <seconds> [target_h]
# hashtest itself monitors power/temps and switches the PSU off; this wrapper adds
# a deadman and a final PSU-off.
FREQ=${1:-200}; SECS=${2:-30}; TGT=${3:-0000ffff}
P="i2ctransfer -f -y 0"
psu_off() { for i in 1 2 3 4 5 6 7 8 9 10; do $P w2@0x2c 0x02 0x00; sleep 0.3; [ "$($P w1@0x2c 0x02 r1)" = 0x00 ] && { echo "wrapper: PSU off confirmed"; return; }; done; echo "WARNING: PSU did not confirm off"; }
trap 'psu_off; [ -n "$DM" ] && kill $DM 2>/dev/null' EXIT
trap 'exit 1' INT TERM
G=/sys/class/gpio
for g in 29 31; do [ -d $G/gpio$g ] || echo $g > $G/export; done
echo low > $G/gpio29/direction
echo high > $G/gpio31/direction           # chips power up held (stock RTOS order)
F=/sys/class/pwm/pwmchip0; [ -d $F/pwm3 ] || echo 3 > $F/export
echo 40000 > $F/pwm3/period; echo 36000 > $F/pwm3/duty_cycle; echo 1 > $F/pwm3/enable   # fan 90 %
sleep 2
( sleep $((SECS + 75)); $P w2@0x2c 0x02 0x00; echo "DEADMAN: PSU forced off" ) &
DM=$!
$P w3@0x2c 0x12 0x34 0x08   # 21.00 V
$P w2@0x2c 0x02 0x01
sleep 2
/root/hashtest "$FREQ" "$SECS" "$TGT"
rc=$?
echo "hashtest exit $rc"
exit $rc
