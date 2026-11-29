// SPDX-License-Identifier: MIT
/*
 * A3197S hashing test for the Avalon Mini 3, run from Linux.
 *
 * Drives the chain with Canaan's canaan_sdk_for_linux A3197S HAL (MIT; linked
 * unmodified) in the same order as the SDK's asic_miner: enumerate, config,
 * 4.8 Mbaud, PLL park, target, RI low (work mode), PLL ramp, core reset +
 * core regs, versions, work, nonce return. Builds its own block headers and
 * verifies every returned nonce with SHA-256d.
 *
 * The caller (hashtest.sh) sets RI high, the fan, and switches the PSU on
 * before this runs. This program watches PSU power and hashboard/chip
 * temperatures throughout and switches the PSU off itself on any limit, on a
 * signal, and on exit.
 *
 * usage: hashtest <freq_MHz> <hash_seconds> [target_h hex, default 0000ffff = diff 65536]
 */
#include <errno.h>
#include <fcntl.h>
#include <linux/i2c-dev.h>
#include <linux/i2c.h>
#include <signal.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/ioctl.h>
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

#define CH 0
#define PSU 0x2c
#define MCU 0x10
#define POUT_MAX_W 650
#define HB_TEMP_MAX_C 75.0
#define CHIP_TEMP_MAX_C 95.0
#define VMASK 0x1fffe000u
#define JOB_SEQ 0x4d4a0001u /* "MJ" */

extern int g_log_level;
static int i2c0 = -1, i2c3 = -1;
static volatile sig_atomic_t g_stop;
static uint64_t t_start;

/* ---------------- I2C: PSU and hashboard MCU ---------------- */
static int i2c_rd(int fd, uint8_t addr, uint8_t reg, uint8_t *buf, int len)
{
    struct i2c_msg m[2] = { { addr, 0, 1, &reg }, { addr, I2C_M_RD, (uint16_t)len, buf } };
    struct i2c_rdwr_ioctl_data q = { m, 2 };
    return ioctl(fd, I2C_RDWR, &q) < 0 ? -1 : 0;
}
static int i2c_wr(int fd, uint8_t addr, uint8_t reg, uint8_t v)
{
    uint8_t b[2] = { reg, v };
    struct i2c_msg m = { addr, 0, 2, b };
    struct i2c_rdwr_ioctl_data q = { &m, 1 };
    return ioctl(fd, I2C_RDWR, &q) < 0 ? -1 : 0;
}
static int psu16(uint8_t reg)
{
    uint8_t b[2];
    return i2c_rd(i2c0, PSU, reg, b, 2) ? -1 : b[0] | b[1] << 8;
}
static void psu_off(void)
{
    if (i2c0 < 0) return;
    for (int i = 0; i < 10; i++) {
        uint8_t v = 1;
        i2c_wr(i2c0, PSU, 0x02, 0);
        usleep(300000);
        if (i2c_rd(i2c0, PSU, 0x02, &v, 1) == 0 && v == 0) {
            printf("PSU off confirmed (vout %d)\n", psu16(0x07));
            return;
        }
    }
    printf("WARNING: PSU did not confirm off\n");
}
static double hb_temp(void)
{
    uint8_t b[3];
    if (i2c_rd(i2c3, MCU, 0x16, b, 3) || (b[1] ^ b[2]) != b[0]) return -999;
    int v = (b[1] | b[2] << 8) & 0xfff;
    if (v & 0x800) v -= 0x1000;
    return v * 0.0625;
}

static void die(const char *why)
{
    printf("ABORT: %s\n", why);
    psu_off();
    exit(3);
}
static void on_sig(int s) { (void)s; g_stop = 1; }

/* The SDK's uart_apply_baud() sets 8N1; the stock Mini 3 RTOS link (and every
 * run verified so far) is 8N2. uart_hdl[] is uart_pro.c's handle table. */
extern struct { int fd; } uart_hdl[];
static void force_8n2(void)
{
    struct termios2 t;
    if (ioctl(uart_hdl[CH].fd, TCGETS2, &t) == 0) {
        t.c_cflag |= CSTOPB;
        ioctl(uart_hdl[CH].fd, TCSETS2, &t);
    }
}

/* ---------------- safety monitor ---------------- */
static double g_chip_tmax = -999;
static void monitor(int verbose_every_s, unsigned shares, unsigned hw, double diff)
{
    static uint64_t last, last_print;
    static int i2c_fail;
    uint64_t now = osif_now_ms();
    if (now - last < 500) return;
    last = now;
    int pout = psu16(0x09), vout = psu16(0x07), iout = psu16(0x08);
    double t = hb_temp();
    if (pout < 0 || t < -900) { if (++i2c_fail >= 4) die("PSU/MCU telemetry lost"); return; }
    i2c_fail = 0;
    char why[96];
    if (pout > POUT_MAX_W) { snprintf(why, sizeof why, "output power %d W > %d W", pout, POUT_MAX_W); die(why); }
    if (t > HB_TEMP_MAX_C) { snprintf(why, sizeof why, "hashboard %.1f C > %.0f C", t, HB_TEMP_MAX_C); die(why); }
    if (g_chip_tmax > CHIP_TEMP_MAX_C) { snprintf(why, sizeof why, "chip %.1f C > %.0f C", g_chip_tmax, CHIP_TEMP_MAX_C); die(why); }
    if (g_stop) die("signal");
    if (verbose_every_s && now - last_print >= (uint64_t)verbose_every_s * 1000) {
        last_print = now;
        double el = (now - t_start) / 1000.0;
        printf("[%6.1fs] vout %.2f V iout %d A pout %d W hb %.1f C chip max %.1f C | shares %u hw %u ~%.2f TH/s\n",
               el, vout / 100.0, iout, pout, t, g_chip_tmax, shares, hw,
               el > 0 ? shares * diff * 4294967296.0 / el / 1e12 : 0);
        fflush(stdout);
    }
}
static void sleep_mon(int ms)
{
    uint64_t end = osif_now_ms() + ms;
    while (osif_now_ms() < end) { monitor(0, 0, 0, 0); osif_sleep_ms(20); }
}

/* ---------------- work ---------------- */
static uint32_t le32(const uint8_t *p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
static void put_le32(uint8_t *p, uint32_t v) { p[0] = v; p[1] = v >> 8; p[2] = v >> 16; p[3] = v >> 24; }

#define NWORK 1024
static struct { uint32_t n2; int used; uint8_t hdr[80]; } g_work[NWORK];
static uint8_t g_prev[32];

static void make_header(uint32_t n2, uint8_t hdr[80])
{
    uint8_t seed[12] = { 'm', 'i', 'n', 'i', '3', 'm', 'j', 0 };
    put_le32(seed + 8, n2);
    memset(hdr, 0, 80);
    put_le32(hdr + 0, 0x20000000u);
    memcpy(hdr + 4, g_prev, 32);
    sha256(seed, sizeof seed, hdr + 36); /* merkle root: any 32 bytes, unique per n2 */
    put_le32(hdr + 68, 0x66000000u + n2 / 16);
    put_le32(hdr + 72, 0x1d00ffffu);
}

/* mc_build_asic_job() from the SDK, minus stratum: header -> avalon_job_in */
static void job_from_header(const uint8_t hdr[80], uint32_t n2, uint16_t chip, avalon_job_in *in)
{
    memset(in, 0, sizeof *in);
    uint32_t base = le32(hdr) & ~VMASK, rolls[8] = { 0, VMASK };
    int nr = 2;
    for (int b = 15; b <= 28 && nr < 8; b++)
        if (VMASK & (1u << b)) rolls[nr++] = 1u << b;
    for (int i = 0; i < 8; i++) in->version[i] = base | rolls[i];
    for (int i = 0; i < 8; i++) in->prev_hash[i] = le32(hdr + 4 + 4 * i);
    for (int i = 0; i < 8; i++) in->merkle_root[i] = le32(hdr + 36 + 4 * i);
    in->ntime = le32(hdr + 68);
    in->nbits = le32(hdr + 72);
    in->user_note[0] = n2;
    in->user_note[1] = JOB_SEQ;
    in->user_note[2] = __builtin_bswap32(((uint32_t)CH << 16) | chip);
}

static void build_work(uint32_t n2, uint16_t chip, struct toast_work *w)
{
    int slot = n2 % NWORK;
    make_header(n2, g_work[slot].hdr);
    g_work[slot].n2 = n2;
    g_work[slot].used = 1;
    avalon_job_in in;
    job_from_header(g_work[slot].hdr, n2, chip, &in);
    avalon_build_work(&in, w);
}

/* ---------------- nonce verification (as core_nonce.c try_nonce) ---------------- */
static unsigned g_share, g_diff1, g_hw, g_unknown, g_per_chip[MAX_ASIC_ON_SINGLE_HASH];
static double g_best;

static void verify(const avalon_nonce_out *o, uint32_t target_h)
{
    int slot = o->nonce2 % NWORK;
    if (o->job_id != JOB_SEQ || !g_work[slot].used || g_work[slot].n2 != o->nonce2) { g_unknown++; return; }
    uint8_t hdr[80], h[32], be[32];
    memcpy(hdr, g_work[slot].hdr, 80);
    uint32_t ver = (le32(hdr) & ~VMASK) | (__builtin_bswap32(o->version) & VMASK);
    put_le32(hdr + 0, ver);
    put_le32(hdr + 68, le32(hdr + 68) + o->ntime);
    put_le32(hdr + 76, __builtin_bswap32(o->nonce));
    sha256d(hdr, 80, h);
    for (int i = 0; i < 32; i++) be[i] = h[31 - i];
    uint32_t top = be[0] << 24 | be[1] << 16 | be[2] << 8 | be[3];
    uint32_t nxt = be[4] << 24 | be[5] << 16 | be[6] << 8 | be[7];
    if (top != 0) { g_hw++; if (g_hw <= 5) printf("  HW error: chip %u n2 %u nonce %08x ver %08x ntime+%u\n", o->asic_id, o->nonce2, o->nonce, o->version, o->ntime); return; }
    double d = 4294901760.0 / (nxt ? nxt : 1); /* 0xffff0000 / bits[223:192] */
    if (d > g_best) g_best = d;
    if (nxt <= target_h) { g_share++; if (o->asic_id < MAX_ASIC_ON_SINGLE_HASH) g_per_chip[o->asic_id]++; }
    else g_diff1++;
}

static void read_chip_temps(int n)
{
    int probe[] = { 0, n / 4, n / 2, 3 * n / 4, n - 1 };
    double mx = -999;
    printf("  chip temps:");
    for (int i = 0; i < 5; i++) {
        double t = -999;
        a3197s_pvt_select_mode(CH, 1, (uint16_t)probe[i]);
        a3197s_fetch_pvt_temp(CH, &t);
        printf(" #%d %.1f", probe[i], t);
        if (t > mx && t < 200) mx = t;
    }
    printf(" C\n");
    g_chip_tmax = mx;
}

int main(int argc, char **argv)
{
    if (argc < 3) { fprintf(stderr, "usage: %s freq_MHz hash_seconds [target_h]\n", argv[0]); return 1; }
    int freq = atoi(argv[1]), secs = atoi(argv[2]);
    uint32_t target_h = argc > 3 ? (uint32_t)strtoul(argv[3], NULL, 16) : 0x0000ffffu;
    double diff = 4294901760.0 / target_h;
    if (freq < INIT_FREQ || freq > 500) { fprintf(stderr, "freq %d outside %d..500\n", freq, INIT_FREQ); return 1; }
    setvbuf(stdout, NULL, _IOLBF, 0);
    signal(SIGINT, on_sig); signal(SIGTERM, on_sig); signal(SIGHUP, on_sig);
    i2c0 = open("/dev/i2c-0", O_RDWR); i2c3 = open("/dev/i2c-3", O_RDWR);
    if (i2c0 < 0 || i2c3 < 0) { perror("i2c"); return 1; }
    atexit(psu_off);
    t_start = osif_now_ms();
    sha256("mini3-mujina-hashtest", 21, g_prev);
    int vout = psu16(0x07);
    printf("start: vout %.2f V, hb %.1f C, freq target %d MHz, %d s, share target_h %08x (diff %.0f)\n",
           vout / 100.0, hb_temp(), freq, secs, target_h, diff);
    if (vout < 2000) die("PSU output not up (caller must power the hashboard)");

    /* 1. bring-up: SDK asic_bringup() */
    uart_init(CH, UART_DEFAULT_BAUD_RATE);
    force_8n2();
    a3197s_enter_work_mode(CH); osif_sleep_ms(1);
    a3197s_enter_config_mode(CH); osif_sleep_ms(1);
    uint32_t n = 0;
    for (int t = 0; t < 5; t++) {
        n = a3197s_enumerate(CH);
        printf("enumerate -> %u chips (try %d)\n", n, t);
        if (n > 0 && n <= MAX_ASIC_ON_SINGLE_HASH) break;
        n = 0;
        a3197s_enter_work_mode(CH); sleep_mon(500);
        a3197s_enter_config_mode(CH); sleep_mon(500);
    }
    if (!n) die("enumeration failed");
    a3197s_config_asic(CH);
    uart_chip_select(CH, A3197S_CHIP_BROADCAST);
    uart_write_baud_cmd(CH, UART_HIGH_BAUD_RATE);
    osif_sleep_ms(30);
    uart_config_baud(CH, UART_HIGH_BAUD_RATE);
    force_8n2();
    osif_sleep_ms(30);
    uart_clear_rxfifo(CH);
    uint32_t st = 0;
    uart_chip_select(CH, (uint16_t)(n - 1));
    if (a3197s_read_reg(CH, A3197S_UART_STATUS, &st, 1)) die("no reply at 4.8 Mbaud");
    printf("%u chips, 4.8 Mbaud, last chip status 0x%08x\n", n, st);
    monitor(1, 0, 0, diff);

    /* 2. PLL park, target, work mode (asic_miner main loop, first passes) */
    uint16_t pts[A3197S_PLL_POINTS];
    for (int i = 0; i < A3197S_PLL_POINTS; i++) pts[i] = INIT_FREQ;
    a3197s_set_freq(pts);
    hal_asic()->set_pll(CH, A3197S_CHIP_BROADCAST, 0);
    uart_chip_select(CH, A3197S_CHIP_BROADCAST);
    avalon_set_target(CH, target_h, 0);
    a3197s_enter_work_mode(CH);
    printf("RI low (work mode), ramping PLL to %d MHz\n", freq);

    /* 3. PLL ramp, as mm_miner's VF steps (stock: about 10 MHz/s; here 20 MHz per 0.5 s) */
    for (int f = INIT_FREQ + FREQ_INTERVAL; ; f += FREQ_INTERVAL) {
        if (f > freq) f = freq;
        for (int i = 0; i < A3197S_PLL_POINTS; i++) pts[i] = (uint16_t)(f + i * FREQ_INTERVAL);
        a3197s_set_freq(pts);
        hal_asic()->set_pll(CH, A3197S_CHIP_BROADCAST, 1);
        sleep_mon(500);
        monitor(1, 0, 0, diff);
        if (f >= freq) break;
    }

    /* 4. core reset + core regs, versions, broadcast work, nonce return (asic_preset_work etc.) */
    uart_chip_select(CH, A3197S_CHIP_BROADCAST);
    a3197s_mx2_reset(CH);
    a3197s_config_coreregs(CH);
    struct toast_work w;
    uint32_t n2 = 0;
    build_work(n2++, 0, &w);
    uart_chip_select(CH, A3197S_CHIP_BROADCAST);
    avalon_set_target(CH, target_h, 0);
    a3197s_write_version(CH, w.version);
    avalon_send_work(CH, &w);
    a3197s_enable_nonce_return(CH);
    printf("hashing for %d s\n", secs);
    uint64_t t_hash = osif_now_ms(), last_temp = 0;
    t_start = t_hash;

    /* 5. main loop: per chip, read nonces then send new work */
    unsigned chip = 0;
    while (osif_now_ms() - t_hash < (uint64_t)secs * 1000) {
        avalon_nonce_out out[TOAST_NONCE_COUNT];
        uart_chip_select(CH, (uint16_t)chip);
        int got = avalon_collect_nonces(CH, out, TOAST_NONCE_COUNT);
        for (int i = 0; i < got; i++) verify(&out[i], target_h);
        build_work(n2++, (uint16_t)chip, &w);
        uart_chip_select(CH, (uint16_t)chip);
        avalon_send_work(CH, &w);
        chip = (chip + 1) % n;
        if (osif_now_ms() - last_temp > 10000) { last_temp = osif_now_ms(); read_chip_temps((int)n); }
        monitor(5, g_share, g_hw, diff);
        osif_sleep_ms(SCAN_CADENCE_MS);
    }

    double el = (osif_now_ms() - t_hash) / 1000.0;
    unsigned active = 0;
    for (unsigned i = 0; i < n; i++) active += g_per_chip[i] > 0;
    printf("RESULT: %.0f s, %u shares at diff %.0f (+%u diff1-only), %u HW errors, %u unknown, "
           "%u/%u chips produced shares, best diff %.0f, ~%.2f TH/s, %u UART errors\n",
           el, g_share, diff, g_diff1, g_hw, g_unknown, active, n, g_best,
           g_share * diff * 4294967296.0 / el / 1e12, uart_get_errcnt(CH));
    printf("per-chip shares:");
    for (unsigned i = 0; i < n; i++) printf(" %u", g_per_chip[i]);
    printf("\n");
    return 0; /* atexit: PSU off */
}
