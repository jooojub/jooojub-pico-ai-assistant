#ifndef _MONITOR_H_
#define _MONITOR_H_

#include <stdint.h>

/*
 * Server monitor screens.
 *
 * The host agent sends a STATS line every couple of seconds; the firmware
 * keeps a short history so graphs can be drawn. Everything here only draws
 * into the current Paint image — the caller pushes it to the LCD.
 */

#define MONITOR_PAGES   3
#define MONITOR_HIST    110      /* samples kept: 2 px each = 220 px graph  */
#define MON_NA          (-1)     /* value not available on this server      */

typedef struct {
    int      cpu;      /* 0..100 %            */
    int      mem;      /* 0..100 %            */
    int      disk;     /* 0..100 %            */
    int      temp;     /* deg C, MON_NA if unknown */
    int      fan;      /* RPM,   MON_NA if unknown */
    uint32_t uptime;   /* seconds             */
} MonStats;

/* Store a new sample (clamps out-of-range values) and append to history. */
void monitor_push(const MonStats *s);

/* Has at least one sample ever been received? */
int  monitor_has_data(void);

/*
 * Draw one page into the current Paint image.
 *   page  : 0 overview, 1 CPU/MEM graphs, 2 temperature/fan/disk
 *   stale : non-zero when the agent stopped sending data
 */
void monitor_draw(int page, int stale);

#endif
