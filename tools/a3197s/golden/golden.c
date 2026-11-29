// SPDX-License-Identifier: MIT
/*
 * Golden transmit trace of Canaan's canaan_sdk_for_linux A3197S HAL (linked
 * unmodified) for the Mini 3 bring-up + hashing sequence used by
 * ../hashtest/hashtest.c, against a fake chip on a wrapped serial port.
 * Output lines: "TX <hex>", "BAUD <n>", "GPIO <pin> <op> <v>", "NONCE ...", "TEMP <c>".
 * The Rust a3197s driver's tests replay the same fake chip and must emit
 * byte-identical TX.
 */
#include <errno.h>
#include <fcntl.h>
#include <stdarg.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
#include <sys/select.h>
#include <unistd.h>
#include <asm/termbits.h>
#include "boardconf.h"
#include "osif.h"
#include "hal.h"
#include "toast_work.h"
#include "toast_nonce.h"
#include "uart_pro.h"
#include "a3197s_reg.h"
#include "a3197s_ops.h"
#include "driver_avalon.h"
#include "sha256.h"

/* ---- osif / board shims ---- */
uint64_t osif_now_ms(void) { static uint64_t t; return t += 1; } /* advances, never stalls */
void osif_sleep_ms(uint32_t ms) { (void)ms; }
void osif_log(osif_loglvl_t lvl, const char *fmt, ...) { (void)lvl; (void)fmt; }
const board_hboard_t board_hboards[] = { BOARD_HBOARD_ROWS };
void gpio_set_direction(int gpio, int dir) { printf("GPIO %d dir %d\n", gpio, dir); }
void gpio_set_value(int gpio, int val) { printf("GPIO %d val %d\n", gpio, val); }

/* ---- fake chip on the wrapped serial port ---- */
static int fake_fd = -1;
static uint8_t rxq[4096]; static int rxh, rxt;
static int init_pending, fifo_reads;
static const uint8_t crc_tab[256] = {
#include "../crc8_table.inc"
};
static uint8_t crc8(const uint8_t *p, int len) { uint8_t c = 0; while (len--) { c ^= *p--; c = crc_tab[c]; } return c; }
static void rx_push(const uint8_t *b, int n) { memcpy(rxq + rxt, b, n); rxt += n; }
static void rx_word(uint32_t v) { uint8_t f[5] = { v, v >> 8, v >> 16, v >> 24 }; f[4] = crc8(&f[3], 4); rx_push(f, 5); }

static void chip_reply(const uint8_t *b, int n)
{
    if (init_pending && n == 5) { /* INIT data word: reply = header + chip count */
        static const uint8_t h[10] = { 0x5a,0x5a,0x5a,0x5a,0x5a,0xff,0xff,0xff,0xff,0x21 };
        rx_push(h, 10); rx_word(66); init_pending = 0; return;
    }
    if (n < 10 || memcmp(b, "\x5a\x5a\x5a\x5a\x5a", 5)) return;
    const uint8_t *c = b + 5;
    if (c[0] == 0xff && c[1] == 0xff && c[2] == 0xff && c[3] == 0xff) { init_pending = 1; return; }
    int mode = (c[1] >> 2) & 3;
    if (mode != 0 || n != 10) return; /* only bare read commands get replies */
    unsigned chip = c[0] | ((c[1] & 3) << 8), reg = (c[2] << 6) | ((c[1] & 0xf0) >> 2), words = c[3];
    uint8_t h[10]; memcpy(h, b, 10);
    if (reg == 0xa0) { /* nonce FIFO: chip 0 on the 1st read has one record, else empty */
        int nw = (chip == 0 && fifo_reads++ == 0) ? 7 : 4;
        h[8] = nw; h[9] = crc8(&h[8], 4);
        rx_push(h, 10);
        uint32_t w[7] = { 0, 0x4d4a0001u, __builtin_bswap32(chip), 0, 0, 0, 0 };
        uint8_t rec[12] = { 0x78,0x56,0x34,0x12, 0x00,0x60,0x00,0x20, 3, 0, 0, 0 }; /* nonce, version, ntime */
        memcpy(&w[4], rec, 12);
        for (int i = 0; i < nw; i++) rx_word(w[i]);
        return;
    }
    rx_push(h, 10);
    for (unsigned i = 0; i < words; i++) {
        uint32_t v = 0;
        if (reg == 0x3ca0) v = 0x2c00 | chip | (chip == 65 ? 0x400 : 0);
        else if (reg == 0x420) v = 152;
        else if (reg == 0x3704) v = 0x01000000u | 0xcb1;
        rx_word(v);
    }
}

int __real_open(const char *p, int f, ...);
int __wrap_open(const char *p, int f, ...)
{
    if (!strcmp(p, "/dev/ttyS3")) return fake_fd = __real_open("/dev/null", O_RDWR);
    return __real_open(p, f);
}
ssize_t __real_write(int fd, const void *b, size_t n);
ssize_t __wrap_write(int fd, const void *b, size_t n)
{
    if (fd != fake_fd) return __real_write(fd, b, n);
    printf("TX ");
    for (size_t i = 0; i < n; i++) printf("%02x", ((const uint8_t *)b)[i]);
    printf("\n");
    chip_reply(b, (int)n);
    return (ssize_t)n;
}
ssize_t __real_read(int fd, void *b, size_t n);
ssize_t __wrap_read(int fd, void *b, size_t n)
{
    if (fd != fake_fd) return __real_read(fd, b, n);
    int k = rxt - rxh; if (k > (int)n) k = (int)n;
    memcpy(b, rxq + rxh, k); rxh += k;
    if (rxh == rxt) rxh = rxt = 0;
    return k;
}
int __wrap_select(int nfds, fd_set *r, fd_set *w, fd_set *e, struct timeval *t)
{
    (void)nfds; (void)w; (void)e; (void)t;
    if (r && FD_ISSET(fake_fd, r) && rxt > rxh) return 1;
    if (r) FD_ZERO(r);
    return 0;
}
int __real_ioctl(int fd, unsigned long req, ...);
int __wrap_ioctl(int fd, unsigned long req, void *arg)
{
    if (fd != fake_fd) return __real_ioctl(fd, req, arg);
    if (req == TCGETS2) { memset(arg, 0, sizeof(struct termios2)); return 0; }
    if (req == TCSETS2) { printf("BAUD %u\n", ((struct termios2 *)arg)->c_ospeed); return 0; }
    if (req == TIOCOUTQ) { *(int *)arg = 0; return 0; }
    return 0;
}
int __wrap_usleep(useconds_t u) { (void)u; return 0; }

/* ---- the hashtest sequence ---- */
#define CH 0
#define VMASK 0x1fffe000u
static uint32_t le32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static void put_le32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }
static uint8_t g_prev[32];
static void make_header(uint32_t n2, uint8_t hdr[80])
{
    uint8_t seed[12] = { 'm', 'i', 'n', 'i', '3', 'm', 'j', 0 };
    put_le32(seed + 8, n2);
    memset(hdr, 0, 80);
    put_le32(hdr + 0, 0x20000000u);
    memcpy(hdr + 4, g_prev, 32);
    sha256(seed, sizeof seed, hdr + 36);
    put_le32(hdr + 68, 0x66000000u + n2 / 16);
    put_le32(hdr + 72, 0x1d00ffffu);
}
static void build_work(uint32_t n2, uint16_t chip, struct toast_work *w)
{
    uint8_t hdr[80]; make_header(n2, hdr);
    avalon_job_in in; memset(&in, 0, sizeof in);
    uint32_t base = le32(hdr) & ~VMASK, rolls[8] = { 0, VMASK }; int nr = 2;
    for (int b = 15; b <= 28 && nr < 8; b++) if (VMASK & (1u << b)) rolls[nr++] = 1u << b;
    for (int i = 0; i < 8; i++) in.version[i] = base | rolls[i];
    for (int i = 0; i < 8; i++) in.prev_hash[i] = le32(hdr + 4 + 4 * i);
    for (int i = 0; i < 8; i++) in.merkle_root[i] = le32(hdr + 36 + 4 * i);
    in.ntime = le32(hdr + 68); in.nbits = le32(hdr + 72);
    in.user_note[0] = n2; in.user_note[1] = 0x4d4a0001u; in.user_note[2] = __builtin_bswap32(((uint32_t)CH << 16) | chip);
    avalon_build_work(&in, w);
}

int main(void)
{
    setvbuf(stdout, NULL, _IOLBF, 0);
    sha256("mini3-mujina-hashtest", 21, g_prev);
    printf("# bring-up\n");
    uart_init(CH, UART_DEFAULT_BAUD_RATE);
    a3197s_enter_work_mode(CH); a3197s_enter_config_mode(CH);
    printf("# enumerate -> %u\n", a3197s_enumerate(CH));
    printf("# config\n");
    a3197s_config_asic(CH);
    printf("# baud\n");
    uart_chip_select(CH, A3197S_CHIP_BROADCAST);
    uart_write_baud_cmd(CH, UART_HIGH_BAUD_RATE);
    uart_config_baud(CH, UART_HIGH_BAUD_RATE);
    uart_clear_rxfifo(CH);
    uint32_t st = 0; uart_chip_select(CH, 65);
    a3197s_read_reg(CH, A3197S_UART_STATUS, &st, 1);
    printf("# status 0x%08x\n", st);
    printf("# pll park\n");
    uint16_t pts[4] = { INIT_FREQ, INIT_FREQ, INIT_FREQ, INIT_FREQ };
    a3197s_set_freq(pts); hal_asic()->set_pll(CH, A3197S_CHIP_BROADCAST, 0);
    printf("# target + work mode\n");
    uart_chip_select(CH, A3197S_CHIP_BROADCAST); avalon_set_target(CH, 0x00ffff00u, 0);
    a3197s_enter_work_mode(CH);
    for (int f = INIT_FREQ + 20; f <= 200; f += 20) {
        printf("# ramp %d\n", f);
        for (int i = 0; i < 4; i++) pts[i] = (uint16_t)(f + 20 * i);
        a3197s_set_freq(pts); hal_asic()->set_pll(CH, A3197S_CHIP_BROADCAST, 1);
    }
    printf("# preset\n");
    uart_chip_select(CH, A3197S_CHIP_BROADCAST); a3197s_mx2_reset(CH); a3197s_config_coreregs(CH);
    struct toast_work w; build_work(0, 0, &w);
    uart_chip_select(CH, A3197S_CHIP_BROADCAST); avalon_set_target(CH, 0x00ffff00u, 0);
    a3197s_write_version(CH, w.version); avalon_send_work(CH, &w); a3197s_enable_nonce_return(CH);
    for (unsigned chip = 0; chip < 3; chip++) {
        printf("# chip %u\n", chip);
        avalon_nonce_out out[TOAST_NONCE_COUNT];
        uart_chip_select(CH, (uint16_t)chip);
        int got = avalon_collect_nonces(CH, out, TOAST_NONCE_COUNT);
        for (int i = 0; i < got; i++)
            printf("NONCE job %08x n2 %u nonce %08x ver %08x asic %u ntime %u\n", out[i].job_id, out[i].nonce2, out[i].nonce, out[i].version, out[i].asic_id, out[i].ntime);
        build_work(1 + chip, (uint16_t)chip, &w);
        uart_chip_select(CH, (uint16_t)chip); avalon_send_work(CH, &w);
    }
    printf("# pvt\n");
    double t = 0; a3197s_pvt_select_mode(CH, 1, 0); a3197s_fetch_pvt_temp(CH, &t);
    printf("TEMP %.3f\n", t);
    return 0;
}
