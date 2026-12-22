#include "shot.h"
#include <stdio.h>
#include <string.h>

#define CHUNK 288                       /* raw bytes per line; a multiple of 3 */

static uint8_t      s_raw[CHUNK];
static int          s_n;
static uint32_t     s_total;
static shot_line_fn s_out;

static bool flush(void) {
    static const char B64[] = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    static char line[8 + CHUNK / 3 * 4 + 1];
    if (s_n == 0) return true;
    char *p = line;
    memcpy(p, "SHOT D ", 7);
    p += 7;
    for (int i = 0; i < s_n; i += 3) {
        int left = s_n - i;
        uint32_t v = (uint32_t)s_raw[i] << 16;
        if (left > 1) v |= (uint32_t)s_raw[i + 1] << 8;
        if (left > 2) v |= s_raw[i + 2];
        *p++ = B64[v >> 18];
        *p++ = B64[(v >> 12) & 63];
        *p++ = left > 1 ? B64[(v >> 6) & 63] : '=';
        *p++ = left > 2 ? B64[v & 63] : '=';
    }
    *p = '\0';
    s_total += (uint32_t)s_n;
    s_n = 0;
    return s_out(line);
}

static bool put(uint8_t b) {
    s_raw[s_n++] = b;
    return s_n < CHUNK || flush();
}

static bool put_px(const uint16_t *px) {
    const uint8_t *b = (const uint8_t *)px;
    return put(b[0]) && put(b[1]);
}

bool shot_send(const uint16_t *fb, int w, int h, shot_line_fn out) {
    char msg[32];
    int n = w * h, i = 0;
    s_n = 0;
    s_total = 0;
    s_out = out;

    snprintf(msg, sizeof(msg), "SHOT BEGIN %d %d", w, h);
    if (!out(msg)) return false;
    while (i < n) {
        int run = 1;
        while (i + run < n && run < 129 && fb[i + run] == fb[i]) run++;
        if (run >= 2) {
            if (!put((uint8_t)(run + 126)) || !put_px(&fb[i])) return false;
            i += run;
            continue;
        }
        int lit = 1;                    /* until the next pair of equal pixels */
        while (i + lit < n && lit < 128 &&
               !(i + lit + 1 < n && fb[i + lit] == fb[i + lit + 1])) lit++;
        if (!put((uint8_t)(lit - 1))) return false;
        for (int k = 0; k < lit; k++) if (!put_px(&fb[i + k])) return false;
        i += lit;
    }
    if (!flush()) return false;
    snprintf(msg, sizeof(msg), "SHOT END %lu", (unsigned long)s_total);
    return out(msg);
}
