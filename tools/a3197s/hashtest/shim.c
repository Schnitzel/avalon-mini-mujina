// SPDX-License-Identifier: MIT
/* Minimal osif + board-table stand-ins for linking the SDK A3197S HAL. */
#include <stdarg.h>
#include <stdio.h>
#include <time.h>
#include <unistd.h>
#include "osif.h"
#include "boardconf.h"
#include "board/board_tables.h"

int g_log_level = OSIF_LOG_WARN;

uint64_t osif_now_ms(void)
{
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return (uint64_t)t.tv_sec * 1000 + t.tv_nsec / 1000000;
}
void osif_sleep_ms(uint32_t ms) { usleep(ms * 1000u); }
void osif_log(osif_loglvl_t lvl, const char *fmt, ...)
{
    if ((int)lvl > g_log_level) return;
    va_list ap;
    va_start(ap, fmt);
    printf("[sdk %d] ", (int)lvl);
    vprintf(fmt, ap);
    printf("\n");
    va_end(ap);
}
const board_hboard_t board_hboards[] = { BOARD_HBOARD_ROWS };
