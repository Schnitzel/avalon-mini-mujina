/* Avalon Mini 3 board constants for building Canaan's canaan_sdk_for_linux
 * A3197S HAL (MIT) standalone. Chain wiring is identical to the Nano3s board
 * header (UART /dev/ttyS3, RI GPIO31, fan PWM3, tach /dev/timer5), so that
 * header is reused; only the chip count and rails differ. */
#ifndef BOARDCONF_H
#define BOARDCONF_H
#define BOARDCONF_SECTION "MINI3"
#define PROD_NAME "Avalon Mini3"
#define MODEL "Mini3"
#define HW_TYPE "M_MM1v1_X1"
#define SW_TYPE "MM319"
#define HBOARD_COUNT (1)
#define FAN_COUNT (1)
#define MAX_ASIC_ON_SINGLE_HASH (66)
#define VOL_MIN 1900   /* 10 mV units on the Mini 3 PSU */
#define VOL_MAX 2200
#define VOL_ENUM 2100  /* stock mm_miner miner_launch(): power_set_vol(2100) */
#define INIT_FREQ 100
#define ADJ_FREQ_INTERVAL 6
#define FREQ_INTERVAL 20
#define BOARD_HEADER "board_nano3s.h"
#include BOARD_HEADER
#endif
