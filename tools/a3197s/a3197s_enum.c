// SPDX-License-Identifier: MIT
/*
 * Minimal A3197S chain enumeration for the Avalon Mini 3, run from Linux.
 *
 * Mirrors a3197s_enumerate() / asic_bringup() and the chip-link framing in
 * Canaan's canaan_sdk_for_linux (apps/miner/hal/asic/a3197s, MIT license):
 * 115200 baud, RI GPIO low then high, broadcast UART_CFG1, chiplast 0,
 * INIT frame with start index 0, then read the reply. Then reads the UART
 * status register of the last chip and of chip 0.
 *
 * Read-only towards the chips apart from the enumeration sequence itself:
 * no PLL, no baud change, no work. The caller powers the hashboard.
 *
 * usage: a3197s_enum [ri_gpio=31] [high_baud, e.g. 4800000]
 */
#include <errno.h>
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <time.h>
#include <unistd.h>
#include <asm/termbits.h>

#define BROADCAST 0x3ff
#define UART_CFG1_ADDR 0x3c84
#define UART_CFG1_DEFAULT 0x12d65a
#define UART_STATUS_ADDR 0x3ca0
enum { READ_MODE = 0, WRITE_MODE = 1, BAUD_MODE = 2, INIT_MODE = 3 };

static const uint8_t crc_tab[256] = {
#include "crc8_table.inc"
};
static const uint8_t hdr[5] = { 0x5a, 0x5a, 0x5a, 0x5a, 0x5a };

static void msleep(int ms) { usleep(ms * 1000); }

/* SDK uart_get_crc8(): walks *backwards* from p for len bytes */
static uint8_t crc8(const uint8_t *p, int len)
{
    uint8_t c = 0;
    while (len--) { c ^= *p--; c = crc_tab[c]; }
    return c;
}

static void hexdump(const char *tag, const uint8_t *b, int n)
{
    printf("%s (%d):", tag, n);
    for (int i = 0; i < n; i++) printf(" %02x", b[i]);
    printf("\n");
}

static int gpio_dir(int pin, const char *dir)
{
    char p[64];
    snprintf(p, sizeof p, "/sys/class/gpio/gpio%d/direction", pin);
    if (access(p, F_OK)) {
        int e = open("/sys/class/gpio/export", O_WRONLY);
        if (e < 0) return -1;
        dprintf(e, "%d", pin);
        close(e);
    }
    int f = open(p, O_WRONLY);
    if (f < 0) return -1;
    int r = write(f, dir, strlen(dir)) < 0;
    close(f);
    return r ? -1 : 0;
}

/*
 * UART3 through the kernel tty driver (/dev/ttyS3, termios2 BOTHER, 8N2 as
 * the stock RT-Smart link). Needs the Linux-only boot (RT-Smart core not
 * started), the 96 MHz uart3 clock (rcS) and the matching kernel DT.
 */
static int fd = -1;

static uint64_t now_us(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000000 + t.tv_nsec / 1000;
}

static int uart_set_baud(unsigned baud)
{
    struct termios2 t;
    if (ioctl(fd, TCGETS2, &t) < 0) return -1;
    t.c_cflag &= ~(CBAUD | CSIZE | PARENB | CRTSCTS);
    t.c_cflag |= BOTHER | CS8 | CSTOPB | CLOCAL | CREAD;
    t.c_ispeed = t.c_ospeed = baud;
    t.c_iflag = t.c_oflag = t.c_lflag = 0;
    t.c_cc[VMIN] = 0; t.c_cc[VTIME] = 0;
    if (ioctl(fd, TCSETS2, &t) < 0) return -1;
    ioctl(fd, TCGETS2, &t);
    printf("ttyS3: %u baud requested, driver reports %u\n", baud, t.c_ospeed);
    return 0;
}

static int uart_open(unsigned baud)
{
    fd = open("/dev/ttyS3", O_RDWR | O_NOCTTY);
    if (fd < 0) return -1;
    return uart_set_baud(baud);
}

static void drain(void)
{
    uint8_t b[256]; int n;
    while ((n = read(fd, b, sizeof b)) > 0) hexdump("  discarded", b, n);
}

static void uart_tx(const uint8_t *b, int n)
{
    if (write(fd, b, n) != n) perror("write");
    ioctl(fd, TCSBRK, 1); /* wait until shifted out */
}

/* read bytes until `idle_ms` with nothing new */
static int uart_rx(uint8_t *b, int max, int idle_ms)
{
    int pos = 0;
    while (pos < max) {
        fd_set s; struct timeval tv = { 0, idle_ms * 1000 };
        FD_ZERO(&s); FD_SET(fd, &s);
        if (select(fd + 1, &s, NULL, NULL, &tv) <= 0) break;
        int n = read(fd, b + pos, max - pos);
        if (n <= 0) break;
        pos += n;
    }
    return pos;
}

static void put_cmd(uint8_t *b, uint8_t b5, uint8_t b6, uint8_t b7, uint8_t b8)
{
    memcpy(b, hdr, 5);
    b[5] = b5; b[6] = b6; b[7] = b7; b[8] = b8;
    b[9] = crc8(&b[8], 4);
}

static void send(const char *tag, const uint8_t *b, int n)
{
    hexdump(tag, b, n);
    uart_tx(b, n);
}

/* SDK uart_write_fifo() for a single data word (or none) */
static void write_reg(uint16_t sel, uint32_t reg, const uint32_t *data, int len, int mode)
{
    uint8_t b[64];
    if (mode == INIT_MODE)
        put_cmd(b, 0xff, 0xff, 0xff, 0xff);
    else
        put_cmd(b, sel & 0xff, ((reg & 0x3c) << 2) | (mode << 2) | ((sel >> 8) & 3), reg >> 6, len);
    if (!data) { send("TX cmd", b, 10); return; }
    for (int i = 0; i < len; i++) {
        uint8_t *f = &b[10 + 5 * i];
        f[0] = data[i]; f[1] = data[i] >> 8; f[2] = data[i] >> 16; f[3] = data[i] >> 24;
        f[4] = crc8(&f[3], 4);
    }
    if (mode == INIT_MODE) {
        send("TX init hdr", b, 10);
        msleep(1);
        send("TX init data", b + 10, 5 * len);
    } else {
        send("TX write", b, 10 + 5 * len);
    }
}

static void set_chiplast(uint16_t sel, int last)
{
    uint8_t b[10];
    put_cmd(b, sel & 0xff, 0x0c | ((sel >> 8) & 3), last << 7, 0);
    send("TX chiplast", b, 10);
}

/* Collect bytes until `ms` of silence, then parse one reply frame. */
static int read_reply(int ms, uint32_t *out, unsigned *chip, unsigned *reg)
{
    uint8_t b[512];
    int pos = uart_rx(b, sizeof b, ms);
    hexdump("RX", b, pos);
    int i = 0;
    while (i + 10 <= pos && memcmp(b + i, hdr, 5)) i++;
    if (i + 10 > pos) { printf("  no frame\n"); return -1; }
    uint8_t *c = b + i + 5;
    if (crc8(&c[3], 4) != c[4]) { printf("  bad header crc\n"); return -1; }
    int words = c[1] == 0xff ? 1 : c[3];
    int mode = (c[1] >> 2) & 3;
    *chip = c[0] | ((c[1] & 3) << 8);
    *reg = (c[2] << 6) | ((c[1] & 0xf0) >> 2);
    printf("  frame at %d: mode %d chip %u reg 0x%x words %d\n", i, mode, *chip, *reg, words);
    for (int w = 0; w < words; w++) {
        uint8_t *f = c + 5 + 5 * w;
        if (f + 5 > b + pos) { printf("  short data\n"); return -1; }
        if (crc8(&f[3], 4) != f[4]) { printf("  bad data crc\n"); return -1; }
        out[w] = f[0] | f[1] << 8 | f[2] << 16 | (uint32_t)f[3] << 24;
        printf("  data[%d] = 0x%08x (%u)\n", w, out[w], out[w]);
    }
    return 0;
}

static int enumerate(void)
{
    uint32_t cfg1 = UART_CFG1_DEFAULT, idx = 0, back = 0;
    unsigned chip, reg;
    write_reg(BROADCAST, UART_CFG1_ADDR, &cfg1, 1, WRITE_MODE);
    set_chiplast(BROADCAST, 0);
    msleep(1);
    drain();
    write_reg(BROADCAST, 0, &idx, 1, INIT_MODE);
    msleep(150);
    if (read_reply(50, &back, &chip, &reg)) return 0;
    return (int)back;
}

int main(int argc, char **argv)
{
    int ri = argc > 1 ? atoi(argv[1]) : 31;
    if (uart_open(115200)) { perror("/dev/ttyS3"); return 1; }
    drain();
    int n = 0;
    for (int t = 0; t < 2 && n <= 0; t++) {
        /* stock Mini 3 sequence (captured with pinsniff on the stock RTOS):
         * RI is already high from before the PSU came on; pulse it low
         * for 1 ms, back high, then enumerate with RI high */
        printf("== try %d: RI gpio%d high -> low 1 ms -> high\n", t, ri);
        if (gpio_dir(ri, "low")) { perror("gpio"); return 1; }
        msleep(1);
        gpio_dir(ri, "high");
        msleep(1);
        drain();
        n = enumerate();
        printf("enumerate -> %d chip(s)\n", n);
        if (n <= 0) msleep(500);
    }
    if (n <= 0 || n > 1023) return 2;
    uint32_t st = 0; unsigned chip, reg;
    for (int k = 0; k < 2; k++) {
        uint16_t sel = k == 0 ? n - 1 : 0;
        printf("== chip %u: read UART_STATUS 0x%x\n", sel, UART_STATUS_ADDR);
        write_reg(sel, UART_STATUS_ADDR, NULL, 1, READ_MODE);
        if (read_reply(20, &st, &chip, &reg) == 0)
            printf("chip %u uart status 0x%08x chiplast:%u freq ratio:%u\n",
                   chip, st, (st >> 10) & 1, st >> 11); /* [9:0] id, [10] chip-last, [31:11] ratio */
    }
    unsigned hb = argc > 2 ? (unsigned)atoi(argv[2]) : 0;
    if (hb) {
        /* SDK asic_bringup(): broadcast baud command (divider m = ceil(24 MHz / baud)),
         * 30 ms, retune the host UART, 30 ms, clear RX, then read the last chip */
        unsigned m = (24000000 + hb - 1) / hb;
        uint8_t b[10];
        put_cmd(b, BROADCAST & 0xff, (BAUD_MODE << 2) | ((BROADCAST >> 8) & 3), m, 0);
        printf("== baud switch to %u (chip divider %u -> %u baud)\n", hb, m, 24000000 / m);
        send("TX baud", b, 10);
        msleep(30);
        uart_set_baud(hb);
        msleep(30);
        drain();
        for (int k = 0; k < 2; k++) {
            uint16_t sel = k == 0 ? n - 1 : 0;
            write_reg(sel, UART_STATUS_ADDR, NULL, 1, READ_MODE);
            if (read_reply(20, &st, &chip, &reg) == 0)
                printf("@%u: chip %u uart status 0x%08x chiplast:%u ratio:%u\n",
                       hb, chip, st, (st >> 10) & 1, (st & 0x7f800) >> 11);
            else
                printf("@%u: chip %u no valid reply\n", hb, sel);
        }
    }
    printf("RESULT: %d chips\n", n);
    return 0;
}
