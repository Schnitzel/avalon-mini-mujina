// SPDX-License-Identifier: MIT
/* Fan PWM polarity / speed probe for the Mini 3: PWM3 (pwmchip0) and the
 * pulse counter on /dev/timer5 (TMIOC_SET_TIMEOUT window, read() = pulses),
 * as in Canaan's SDK hal/platform/linux/{fan_dev,timer}.c.
 * usage: fanprobe duty_pct [duty_pct ...]   (restores nothing; caller sets the final duty) */
#include <fcntl.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/ioctl.h>
#include <unistd.h>
#define TMIOC_SET_TIMEOUT _IOW('T', 0x20, int)
static void wr(const char *p, long v) { FILE *f = fopen(p, "w"); if (f) { fprintf(f, "%ld", v); fclose(f); } }
int main(int argc, char **argv)
{
    const char *P = "/sys/class/pwm/pwmchip0/pwm3";
    int t = open("/dev/timer5", O_RDONLY);
    if (t < 0) { perror("/dev/timer5"); return 1; }
    int win = 1;
    ioctl(t, TMIOC_SET_TIMEOUT, &win);
    for (int i = 1; i < argc; i++) {
        int pct = atoi(argv[i]);
        char p[96];
        snprintf(p, sizeof p, "%s/duty_cycle", P);
        wr(p, 40000L * pct / 100);
        sleep(4);
        unsigned v = 0;
        int n = read(t, &v, sizeof v);
        printf("duty %3d%%: %u pulses/s (read %d) -> %u rpm at 2 pulses/rev, %u at 3\n", pct, v, n, v * 30, v * 20);
        fflush(stdout);
    }
    return 0;
}
