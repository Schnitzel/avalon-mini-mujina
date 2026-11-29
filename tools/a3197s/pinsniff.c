// SPDX-License-Identifier: MIT
/*
 * Software logic analyser for the Mini 3 ASIC chain pins, run from Linux
 * while the stock RT-Smart asic_miner drives them.
 *
 * Polls the IOMUX pad-input bit (bit 31) of IO31 (chain RST/RI), IO32
 * (UART3 TXD) and IO33 (UART3 RXD), plus GPIO bank 0 DR bit 31, and records
 * every change with the 27 MHz rdtime counter. Then decodes both UART lines
 * at 115200 8N2 and prints GPIO31 edges and the frames in time order.
 *
 * Phase 1 (slow, 0.5 ms): log GPIO bank0 DR/DDR and UART3 IER/LCR changes,
 * wait for the first IO31/IO32 activity. Phase 2 (SCHED_FIFO busy loop,
 * `secs` long): capture edges. Needs sched_rt_runtime_us = -1.
 *
 * usage: pinsniff [secs=3] [max_wait_s=120]
 */
#include <fcntl.h>
#include <sched.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#define TB_HZ 27000000.0
#define MAXE (1 << 20)

static volatile uint32_t *iomux, *gpio0, *uart3;
static uint32_t et[MAXE];
static uint8_t ev[MAXE];
/* phase 2 also stops after a fixed loop count, so a stalled rdtime cannot
 * leave a SCHED_FIFO busy loop running */
static int ne;

static inline uint64_t rdtime(void) { uint64_t t; __asm__ volatile("rdtime %0" : "=r"(t)); return t; }

static volatile uint32_t *map(int fd, unsigned long a)
{
    void *p = mmap(NULL, 4096, PROT_READ, MAP_SHARED, fd, a);
    if (p == MAP_FAILED) { perror("mmap"); exit(1); }
    return p;
}

static inline uint8_t sample(void)
{
    return (iomux[31] >> 31) | ((iomux[32] >> 31) << 1) | ((iomux[33] >> 31) << 2) | (((gpio0[0] >> 31) & 1) << 3);
}

/* line level at tick t (mask selects the line) */
static int level_at(uint32_t t, uint8_t mask)
{
    int lo = 0, hi = ne - 1;
    if (t < et[0]) return !!(ev[0] & mask);
    while (lo < hi) { int m = (lo + hi + 1) / 2; if (et[m] <= t) lo = m; else hi = m - 1; }
    return !!(ev[lo] & mask);
}

struct byte { uint32_t t; uint8_t v, line, err; };
static struct byte bytes[8192];
static int nb;

static void decode(uint8_t mask, int line, double baud)
{
    double bit = TB_HZ / baud;
    int i = 1;
    while (i < ne && nb < (int)(sizeof bytes / sizeof bytes[0])) {
        /* falling edge on this line */
        if (!((ev[i - 1] & mask) && !(ev[i] & mask))) { i++; continue; }
        uint32_t s = et[i];
        uint8_t v = 0;
        for (int b = 0; b < 8; b++) v |= level_at(s + (uint32_t)((1.5 + b) * bit), mask) << b;
        int stop = level_at(s + (uint32_t)(9.5 * bit), mask);
        bytes[nb++] = (struct byte){ s, v, (uint8_t)line, (uint8_t)!stop };
        uint32_t next = s + (uint32_t)(9.6 * bit);
        while (i < ne && et[i] < next) i++;
    }
}

static int cmpb(const void *a, const void *b)
{
    const struct byte *x = a, *y = b;
    return x->t < y->t ? -1 : x->t > y->t;
}

int main(int argc, char **argv)
{
    double secs = argc > 1 ? atof(argv[1]) : 3;
    int max_wait = argc > 2 ? atoi(argv[2]) : 120;
    int fd = open("/dev/mem", O_RDONLY | O_SYNC);
    if (fd < 0) { perror("/dev/mem"); return 1; }
    iomux = map(fd, 0x91105000); gpio0 = map(fd, 0x9140b000); uart3 = map(fd, 0x91403000);

    /* phase 1: busy-poll at normal priority (shares the CPU with mm_miner),
     * log GPIO/UART3 register changes and RST pad edges, trigger on the
     * first TX (IO32) edge */
    uint32_t dr = gpio0[0], ddr = gpio0[1], ier = uart3[1], lcr = uart3[3];
    uint8_t s0 = sample();
    uint64_t p0 = rdtime(), pend = p0 + (uint64_t)max_wait * 27000000ULL;
    printf("start: gpio0 dr=%08x ddr=%08x uart3 ier=%02x lcr=%02x pads=%x\n", dr, ddr, ier, lcr, s0);
    fflush(stdout);
    for (uint64_t it = 0;; it++) {
        uint64_t now = rdtime();
        if (now > pend) { printf("no TX activity within %d s\n", max_wait); return 2; }
        uint8_t s = sample();
        if ((s ^ s0) & 0x9)
            printf("t=%10.4fms RST dr=%d pad=%d\n", (now - p0) / 27000.0, (s >> 3) & 1, s & 1);
        if ((it & 1023) == 0) {
            uint32_t d = gpio0[0], dd = gpio0[1], ie = uart3[1], lc = uart3[3];
            if (d != dr || dd != ddr || ie != ier || lc != lcr) {
                printf("t=%10.4fms gpio0 dr=%08x ddr=%08x uart3 ier=%02x lcr=%02x\n",
                       (now - p0) / 27000.0, d, dd, ie, lc);
                dr = d; ddr = dd; ier = ie; lcr = lc;
            }
        }
        if ((s ^ s0) & 0x4) { printf("t=%10.4fms trigger: RX edge, pads %x -> %x\n", (now - p0) / 27000.0, s0, s); break; }
        s0 = s;
    }
    fflush(stdout);

    /* phase 2 */
    struct sched_param sp = { .sched_priority = 50 };
    if (sched_setscheduler(0, SCHED_FIFO, &sp)) perror("SCHED_FIFO");
    mlockall(MCL_CURRENT | MCL_FUTURE);
    uint64_t t0 = rdtime(), end = t0 + (uint64_t)(secs * TB_HZ), loops = 0, t;
    uint8_t last = 0xff;
    while ((t = rdtime()) < end && ne < MAXE && loops < 400000000ULL) {
        uint8_t s = sample();
        loops++;
        if (s != last) { et[ne] = (uint32_t)(t - t0); ev[ne++] = s; last = s; }
    }
    sp.sched_priority = 0;
    sched_setscheduler(0, SCHED_OTHER, &sp);
    printf("captured %d edges in %.3f s, %.2f Msample/s%s\n", ne, (t - t0) / TB_HZ,
           loops / ((t - t0) / TB_HZ) / 1e6, ne >= MAXE ? " (buffer full)" : "");

    /* GPIO31 edges (DR bit and pad) */
    for (int i = 1; i < ne; i++)
        if ((ev[i] ^ ev[i - 1]) & 0x9)
            printf("%10.4f ms  RST/RI dr=%d pad=%d\n", et[i] / 27000.0, (ev[i] >> 3) & 1, ev[i] & 1);

    decode(0x2, 0, 115200); /* TX (controller -> chain) */
    decode(0x4, 1, 115200); /* RX (chain -> controller) */
    qsort(bytes, nb, sizeof bytes[0], cmpb);
    int shown = 0;
    for (int i = 0; i < nb && shown < 1500; ) {
        int line = bytes[i].line, j = i;
        printf("%10.4f ms  %s", bytes[i].t / 27000.0, line ? "RX" : "TX");
        /* group bytes on the same line with < 3 byte-times gap */
        while (j < nb && bytes[j].line == line &&
               (j == i || bytes[j].t - bytes[j - 1].t < 3 * 2343)) {
            printf(" %02x%s", bytes[j].v, bytes[j].err ? "!" : "");
            j++; shown++;
        }
        printf("\n");
        i = j;
    }
    printf("decoded %d bytes (! = stop-bit error)\n", nb);
    return 0;
}
