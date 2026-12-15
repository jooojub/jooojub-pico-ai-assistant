#include "monitor.h"
#include "GUI_Paint.h"
#include "fonts.h"
#include <stdio.h>
#include <string.h>

/* Palette (RGB565) */
#define COL_BG      BLACK
#define COL_TEXT    WHITE
#define COL_DIM     GRAY
#define COL_GRID    0x2104          /* very dark gray */
#define COL_OK      GREEN
#define COL_WARN    YELLOW
#define COL_CRIT    RED

#define SCREEN_W    240
#define MARGIN      8

static MonStats g_cur;
static int      g_have_data = 0;

static uint8_t  g_cpu_h[MONITOR_HIST];
static uint8_t  g_mem_h[MONITOR_HIST];
static uint8_t  g_temp_h[MONITOR_HIST];    /* 0 == no sample */
static int      g_hist_n = 0;              /* valid samples, right-aligned */

/* ------------------------------------------------------------------ */
/* Data                                                                */
/* ------------------------------------------------------------------ */
static int clamp_i(int v, int lo, int hi) {
    return v < lo ? lo : (v > hi ? hi : v);
}

static void hist_push(uint8_t *h, uint8_t v) {
    memmove(h, h + 1, MONITOR_HIST - 1);
    h[MONITOR_HIST - 1] = v;
}

void monitor_push(const MonStats *s) {
    g_cur.cpu    = clamp_i(s->cpu,  0, 100);
    g_cur.mem    = clamp_i(s->mem,  0, 100);
    g_cur.disk   = clamp_i(s->disk, 0, 100);
    g_cur.temp   = s->temp < 0 ? MON_NA : clamp_i(s->temp, 0, 255);
    g_cur.fan    = s->fan  < 0 ? MON_NA : s->fan;
    g_cur.uptime = s->uptime;

    hist_push(g_cpu_h,  (uint8_t)g_cur.cpu);
    hist_push(g_mem_h,  (uint8_t)g_cur.mem);
    hist_push(g_temp_h, (uint8_t)(g_cur.temp == MON_NA ? 0 : g_cur.temp));
    if (g_hist_n < MONITOR_HIST) g_hist_n++;
    g_have_data = 1;
}

int monitor_has_data(void) { return g_have_data; }

/* ------------------------------------------------------------------ */
/* Helpers                                                             */
/* ------------------------------------------------------------------ */
static UWORD level_color(int pct) {
    if (pct >= 85) return COL_CRIT;
    if (pct >= 60) return COL_WARN;
    return COL_OK;
}

static UWORD temp_color(int c) {
    if (c >= 80) return COL_CRIT;
    if (c >= 65) return COL_WARN;
    return COL_OK;
}

static void text(int x, int y, const char *s, sFONT *f, UWORD fg) {
    Paint_DrawString_EN((UWORD)x, (UWORD)y, s, f, fg, COL_BG);
}

/* Right-aligned text ending at x_right */
static void text_r(int x_right, int y, const char *s, sFONT *f, UWORD fg) {
    int w = (int)strlen(s) * (int)f->Width;
    text(x_right - w, y, s, f, fg);
}

static void fmt_uptime(char *out, size_t n, uint32_t s) {
    uint32_t d = s / 86400, h = (s / 3600) % 24, m = (s / 60) % 60;
    if (d > 0)       snprintf(out, n, "%ud %02uh", (unsigned)d, (unsigned)h);
    else if (h > 0)  snprintf(out, n, "%uh %02um", (unsigned)h, (unsigned)m);
    else             snprintf(out, n, "%um %02us", (unsigned)m, (unsigned)(s % 60));
}

static void hbar(int x, int y, int w, int h, int pct, UWORD color) {
    Paint_DrawRectangle((UWORD)x, (UWORD)y, (UWORD)(x + w), (UWORD)(y + h),
                        COL_DIM, DOT_PIXEL_1X1, DRAW_FILL_EMPTY);
    int fill = (w - 2) * pct / 100;
    if (fill > 0)
        Paint_DrawRectangle((UWORD)(x + 1), (UWORD)(y + 1),
                            (UWORD)(x + 1 + fill), (UWORD)(y + h - 1),
                            color, DOT_PIXEL_1X1, DRAW_FILL_FULL);
}

static void draw_header(const char *title, int stale) {
    text(MARGIN, 4, title, &Font20, COL_TEXT);
    if (stale) {
        text_r(SCREEN_W - MARGIN, 6, "NO SIGNAL", &Font16, COL_CRIT);
    } else {
        char up[16];
        fmt_uptime(up, sizeof(up), g_cur.uptime);
        text_r(SCREEN_W - MARGIN, 6, up, &Font16, COL_DIM);
    }
    Paint_DrawLine(MARGIN, 28, SCREEN_W - MARGIN, 28, COL_DIM, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
}

static void draw_page_dots(int page) {
    for (int i = 0; i < MONITOR_PAGES; i++) {
        int cx = 120 + (i - (MONITOR_PAGES - 1) / 2) * 14;
        Paint_DrawCircle((UWORD)cx, 232, 3,
                         i == page ? COL_TEXT : COL_DIM, DOT_PIXEL_1X1,
                         i == page ? DRAW_FILL_FULL : DRAW_FILL_EMPTY);
    }
}

/* One labelled percent bar, 40 px tall block starting at y. */
static void draw_pct_row(int y, const char *label, int pct) {
    char v[8];
    UWORD col = level_color(pct);
    snprintf(v, sizeof(v), "%d%%", pct);
    text(MARGIN, y, label, &Font16, COL_TEXT);
    text_r(SCREEN_W - MARGIN, y, v, &Font16, col);
    hbar(MARGIN, y + 20, SCREEN_W - 2 * MARGIN, 12, pct, col);
}

/*
 * Area graph of a history buffer inside the box (x, y, w, h).
 * values 0..vmax map to the box height; value 0 in `skip_zero` mode = gap.
 */
static void draw_graph(int x, int y, int w, int h, const uint8_t *hist,
                       int vmin, int vmax, int temp_mode) {
    Paint_DrawRectangle((UWORD)x, (UWORD)y, (UWORD)(x + w), (UWORD)(y + h),
                        COL_DIM, DOT_PIXEL_1X1, DRAW_FILL_EMPTY);
    /* 50 % guide line */
    for (int gx = x + 2; gx < x + w - 1; gx += 6)
        Paint_DrawPoint((UWORD)gx, (UWORD)(y + h / 2), COL_GRID, DOT_PIXEL_1X1, DOT_FILL_AROUND);

    int inner_h = h - 2;
    int first = MONITOR_HIST - g_hist_n;
    for (int i = first; i < MONITOR_HIST; i++) {
        int v = hist[i];
        if (temp_mode && v == 0) continue;
        int span = vmax - vmin;
        int lv   = clamp_i(v - vmin, 0, span);
        int bar  = lv * inner_h / span;
        if (bar < 1) bar = 1;
        int px   = x + 1 + i * 2;
        UWORD col = temp_mode ? temp_color(v) : level_color(v);
        Paint_DrawLine((UWORD)px,       (UWORD)(y + h - 1), (UWORD)px,       (UWORD)(y + h - 1 - bar), col, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        Paint_DrawLine((UWORD)(px + 1), (UWORD)(y + h - 1), (UWORD)(px + 1), (UWORD)(y + h - 1 - bar), col, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
    }
}

/* ------------------------------------------------------------------ */
/* Pages                                                               */
/* ------------------------------------------------------------------ */
static void page_overview(void) {
    draw_pct_row(36,  "CPU",  g_cur.cpu);
    draw_pct_row(76,  "MEM",  g_cur.mem);
    draw_pct_row(116, "DISK", g_cur.disk);

    char v[16];
    text(MARGIN, 166, "TEMP", &Font16, COL_TEXT);
    if (g_cur.temp == MON_NA) {
        text_r(SCREEN_W - MARGIN, 162, "N/A", &Font24, COL_DIM);
    } else {
        snprintf(v, sizeof(v), "%d C", g_cur.temp);
        text_r(SCREEN_W - MARGIN, 162, v, &Font24, temp_color(g_cur.temp));
    }

    text(MARGIN, 198, "FAN", &Font16, COL_TEXT);
    if (g_cur.fan == MON_NA) {
        text_r(SCREEN_W - MARGIN, 194, "N/A", &Font24, COL_DIM);
    } else {
        snprintf(v, sizeof(v), "%d RPM", g_cur.fan);
        text_r(SCREEN_W - MARGIN, 194, v, &Font24, COL_TEXT);
    }
}

static void page_cpu_mem(void) {
    char v[8];

    snprintf(v, sizeof(v), "%d%%", g_cur.cpu);
    text(MARGIN, 34, "CPU", &Font16, COL_TEXT);
    text_r(SCREEN_W - MARGIN, 34, v, &Font16, level_color(g_cur.cpu));
    draw_graph(MARGIN, 54, 2 * MONITOR_HIST + 2, 66, g_cpu_h, 0, 100, 0);

    snprintf(v, sizeof(v), "%d%%", g_cur.mem);
    text(MARGIN, 130, "MEM", &Font16, COL_TEXT);
    text_r(SCREEN_W - MARGIN, 130, v, &Font16, level_color(g_cur.mem));
    draw_graph(MARGIN, 150, 2 * MONITOR_HIST + 2, 66, g_mem_h, 0, 100, 0);
}

static void page_thermal(void) {
    char v[16];

    text(MARGIN, 36, "TEMP", &Font16, COL_TEXT);
    if (g_cur.temp == MON_NA) {
        text_r(SCREEN_W - MARGIN, 32, "N/A", &Font24, COL_DIM);
    } else {
        snprintf(v, sizeof(v), "%d C", g_cur.temp);
        text_r(SCREEN_W - MARGIN, 32, v, &Font24, temp_color(g_cur.temp));
    }
    draw_graph(MARGIN, 62, 2 * MONITOR_HIST + 2, 70, g_temp_h, 20, 100, 1);
    text(MARGIN + 4, 64, "100", &Font12, COL_DIM);
    text(MARGIN + 4, 120, "20", &Font12, COL_DIM);

    text(MARGIN, 148, "FAN", &Font16, COL_TEXT);
    if (g_cur.fan == MON_NA) {
        text_r(SCREEN_W - MARGIN, 144, "N/A", &Font24, COL_DIM);
    } else {
        snprintf(v, sizeof(v), "%d RPM", g_cur.fan);
        text_r(SCREEN_W - MARGIN, 144, v, &Font24, COL_TEXT);
    }

    draw_pct_row(184, "DISK", g_cur.disk);
}

/* ------------------------------------------------------------------ */
void monitor_draw(int page, int stale) {
    static const char *titles[MONITOR_PAGES] = { "SERVER", "LOAD", "THERMAL" };

    if (page < 0) page = 0;
    if (page >= MONITOR_PAGES) page = MONITOR_PAGES - 1;

    Paint_Clear(COL_BG);

    if (!g_have_data) {
        draw_header(titles[page], 1);
        text(MARGIN, 100, "Waiting for", &Font20, COL_TEXT);
        text(MARGIN, 124, "server agent...", &Font20, COL_TEXT);
        draw_page_dots(page);
        return;
    }

    draw_header(titles[page], stale);
    switch (page) {
        case 0:  page_overview(); break;
        case 1:  page_cpu_mem();  break;
        default: page_thermal();  break;
    }
    draw_page_dots(page);
}
