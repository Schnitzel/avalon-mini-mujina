#!/bin/sh
# Power the Mini 3 hashboard at the stock enumeration voltage (21.00 V),
# enumerate the A3197S chain from Linux, then power off again.
# Safety: fan first; PSU forced off on any exit and by a 45 s deadman;
# abort if output power > 150 W or hashboard temp > 75 C.
P="i2ctransfer -f -y 0"
psu_off() {
  for i in 1 2 3 4 5 6 7 8 9 10; do
    $P w2@0x2c 0x02 0x00; sleep 0.3
    [ "$($P w1@0x2c 0x02 r1)" = 0x00 ] && { echo "PSU off confirmed (vout=$(r16 0x07))"; return; }
  done
  echo "WARNING: PSU did not confirm off"
}
trap 'psu_off; [ -n "$DM" ] && kill $DM 2>/dev/null' EXIT
trap 'exit 1' INT TERM

r16() { set -- $($P w1@0x2c $1 r2) ; echo $(( $1 + 256 * $2 )); }
temp() { set -- $(i2ctransfer -f -y 3 w1@0x10 0x16 r3 2>/dev/null) ; [ $# = 3 ] && echo $(( ( ($2 + 256 * $3) & 0x7ff ) / 16 )) || echo -1; }
status() { echo "[$1] vin=$(r16 0x06) vout=$(r16 0x07) iout=$(r16 0x08) pout=$(r16 0x09) err=$(r16 0x05) hb_temp=$(temp)C"; }
check() {
  p=$(r16 0x09); t=$(temp)
  if [ "$p" -gt 150 ] || [ "$t" -gt 75 ]; then echo "ABORT: pout=$p W temp=$t C"; exit 1; fi
}

# GPIO29 output low, as stock board_gpio_init() leaves it
[ -d /sys/class/gpio/gpio29 ] || echo 29 > /sys/class/gpio/export
echo low > /sys/class/gpio/gpio29/direction

# chain RI/RST high BEFORE power, as the stock RTOS does (chips power up held)
[ -d /sys/class/gpio/gpio31 ] || echo 31 > /sys/class/gpio/export
echo high > /sys/class/gpio/gpio31/direction

# fan 60 % (PWM3, 25 kHz)
cd /sys/class/pwm/pwmchip0 && { [ -d pwm3 ] || echo 3 > export; echo 40000 > pwm3/period; echo 24000 > pwm3/duty_cycle; echo 1 > pwm3/enable; }
cd /
sleep 2

( sleep 45; $P w2@0x2c 0x02 0x00; echo "DEADMAN: PSU forced off" ) &
DM=$!

status before
$P w3@0x2c 0x12 0x34 0x08   # Vout command 2100 = 21.00 V
$P w2@0x2c 0x02 0x01        # PSU on
for i in 1 2 3 4; do sleep 0.5; status "on +${i}x0.5s"; check; done

/root/a3197s_enum 31 4800000
rc=$?
status after-enum; check
sleep 1
status final
exit $rc
