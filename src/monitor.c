#include "monitor.h"
#include "gfx.h"
#include <stdio.h>
#include <math.h>
#include <string.h>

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
/* Theme selection                                                     */
/* ------------------------------------------------------------------ */
static int g_theme = 0;

void monitor_set_theme(int t) { g_theme = clamp_i(t, 0, MONITOR_THEMES - 1); }
int  monitor_theme(void)      { return g_theme; }
int  monitor_theme_next(void) { g_theme = (g_theme + 1) % MONITOR_THEMES; return g_theme; }

/* ------------------------------------------------------------------ */
/* Shared helpers                                                      */
/* ------------------------------------------------------------------ */
static const char *const PAGE_TITLES[MONITOR_PAGES] = { "SERVER", "LOAD", "THERMAL" };

static gcol_t lvl(int v, gcol_t ok, gcol_t warn, gcol_t crit, int a, int b) {
    return v >= b ? crit : (v >= a ? warn : ok);
}

static void fmt_uptime(char *out, size_t n, uint32_t s) {
    uint32_t d = s / 86400, h = (s / 3600) % 24, m = (s / 60) % 60;
    if (d > 0)       snprintf(out, n, "%ud %02uh", (unsigned)d, (unsigned)h);
    else if (h > 0)  snprintf(out, n, "%uh %02um", (unsigned)h, (unsigned)m);
    else             snprintf(out, n, "%um %02us", (unsigned)m, (unsigned)(s % 60));
}

static void fmt_temp(char *out, size_t n) {
    if (g_cur.temp == MON_NA) snprintf(out, n, "N/A");
    else                      snprintf(out, n, "%d" DEG_SIGN "C", g_cur.temp);
}

static void fmt_fan(char *out, size_t n, int with_unit) {
    if (g_cur.fan == MON_NA)  snprintf(out, n, "N/A");
    else                      snprintf(out, n, with_unit ? "%d rpm" : "%d", g_cur.fan);
}

static void page_dots(int page, int y, gcol_t on, gcol_t off, float r, float gap) {
    for (int i = 0; i < MONITOR_PAGES; i++) {
        float cx = 120.f + (float)(i - (MONITOR_PAGES - 1) / 2) * gap;
        gfx_circle(cx, (float)y, i == page ? r + 0.6f : r, i == page ? on : off, 255);
    }
}

/* ================================================================== */
/* Theme 0 — Minimal: black, huge thin numbers, hairline bars          */
/* ================================================================== */
#define M_BG     C565(0x000000)
#define M_FG     C565(0xF4F4F5)
#define M_DIM    C565(0x71717A)
#define M_FAINT  C565(0x202024)
#define M_OK     C565(0x5EEAD4)
#define M_WARN   C565(0xFBBF24)
#define M_CRIT   C565(0xF87171)
#define M_VIO    C565(0xA78BFA)

static gcol_t m_lvl(int v)           { return lvl(v, M_OK, M_WARN, M_CRIT, 60, 85); }
static gcol_t m_tlvl(int t)          { return t == MON_NA ? M_DIM : lvl(t, M_OK, M_WARN, M_CRIT, 65, 80); }

static void m_header(int page, int stale) {
    gfx_text(&aa_bold10, 16, 14, PAGE_TITLES[page], M_DIM, GA_LEFT, 2);
    if (stale) {
        gfx_text(&aa_bold10, 224, 14, "NO SIGNAL", M_CRIT, GA_RIGHT, 1);
    } else if (g_have_data) {
        char up[16];
        fmt_uptime(up, sizeof(up), g_cur.uptime);
        gfx_text(&aa_reg10, 224, 14, up, M_DIM, GA_RIGHT, 0);
    }
}

static void m_row(int y, const char *label, int pct) {
    char v[8];
    snprintf(v, sizeof(v), "%d%%", pct);
    gfx_text(&aa_reg10, 16, y, label, M_DIM, GA_LEFT, 0);
    gfx_text(&aa_bold13, 224, y - 2, v, M_FG, GA_RIGHT, 0);
    gfx_hbar(16, y + 17, 208, 3, pct, M_FAINT, m_lvl(pct));
}

static void m_page_overview(void) {
    char v[16];
    gfx_text(&aa_reg10, 16, 40, "CPU", M_DIM, GA_LEFT, 0);
    snprintf(v, sizeof(v), "%d", g_cur.cpu);
    int w = gfx_text(&aa_light80, 14, 50, v, g_cur.cpu >= 60 ? m_lvl(g_cur.cpu) : M_FG, GA_LEFT, 0);
    gfx_text(&aa_light26, 10 + w, 112, "%", M_DIM, GA_LEFT, 0);

    m_row(142, "MEM",  g_cur.mem);
    m_row(172, "DISK", g_cur.disk);

    fmt_temp(v, sizeof(v));
    gfx_text(&aa_bold15, 16, 204, v, m_tlvl(g_cur.temp), GA_LEFT, 0);
    fmt_fan(v, sizeof(v), 1);
    gfx_text(&aa_reg11, 224, 207, v, M_DIM, GA_RIGHT, 0);
}

static void m_page_load(void) {
    char v[8];
    for (int i = 0; i < 2; i++) {
        int y = 38 + i * 94;
        int pct = i == 0 ? g_cur.cpu : g_cur.mem;
        snprintf(v, sizeof(v), "%d%%", pct);
        gfx_text(&aa_reg10, 16, y, i == 0 ? "CPU" : "MEM", M_DIM, GA_LEFT, 0);
        gfx_text(&aa_light22, 224, y - 4, v, M_FG, GA_RIGHT, 0);
        gfx_chart(16, y + 22, 224, y + 76, i == 0 ? g_cpu_h : g_mem_h,
                  MONITOR_HIST, g_hist_n, 0, 0, 100, i == 0 ? M_OK : M_VIO, 1.6f, 90, 1);
    }
}

static void m_page_thermal(void) {
    char v[16];
    gfx_text(&aa_reg10, 16, 38, "TEMP", M_DIM, GA_LEFT, 0);
    if (g_cur.temp == MON_NA) {
        gfx_text(&aa_light62, 14, 46, "N/A", M_DIM, GA_LEFT, 0);
    } else {
        snprintf(v, sizeof(v), "%d", g_cur.temp);
        int w = gfx_text(&aa_light62, 14, 46, v, M_FG, GA_LEFT, 0);
        gfx_text(&aa_light22, 18 + w, 60, DEG_SIGN "C", M_DIM, GA_LEFT, 0);
    }
    gfx_chart(16, 120, 224, 162, g_temp_h, MONITOR_HIST, g_hist_n, 1, 20, 100,
              m_tlvl(g_cur.temp == MON_NA ? 0 : g_cur.temp), 1.6f, 90, 1);

    gfx_text(&aa_reg10, 16, 174, "FAN", M_DIM, GA_LEFT, 0);
    fmt_fan(v, sizeof(v), 1);
    gfx_text(&aa_bold13, 224, 172, v, M_FG, GA_RIGHT, 0);
    m_row(196, "DISK", g_cur.disk);
}

static void draw_minimal(int page, int stale) {
    gfx_fill(M_BG);
    m_header(page, stale);
    if (!g_have_data) {
        gfx_text(&aa_bold15, 16, 96, "Waiting for", M_FG, GA_LEFT, 0);
        gfx_text(&aa_bold15, 16, 118, "server agent...", M_DIM, GA_LEFT, 0);
    } else {
        switch (page) {
            case 0:  m_page_overview(); break;
            case 1:  m_page_load();     break;
            default: m_page_thermal();  break;
        }
    }
    page_dots(page, 232, M_FG, M_FAINT, 1.8f, 9.f);
}

/* ================================================================== */
/* Theme 1 — Gauge: navy cards, ring gauges                            */
/* ================================================================== */
#define G_BG     C565(0x0A0F1F)
#define G_CARD   C565(0x131A33)
#define G_FG     C565(0xE8EDFF)
#define G_DIM    C565(0x8B95B8)
#define G_TRACK  C565(0x252E52)
#define G_CY     C565(0x38BDF8)
#define G_VI     C565(0x818CF8)
#define G_GR     C565(0x34D399)
#define G_AM     C565(0xFBBF24)
#define G_RD     C565(0xFB7185)

static gcol_t g_lvl(int v, gcol_t ok)  { return lvl(v, ok, G_AM, G_RD, 60, 85); }
static gcol_t g_tlvl(int t)            { return t == MON_NA ? G_DIM : lvl(t, G_GR, G_AM, G_RD, 65, 80); }

static void g_header(int page, int stale) {
    int worst = g_cur.cpu > g_cur.mem ? g_cur.cpu : g_cur.mem;
    if (g_cur.disk > worst) worst = g_cur.disk;
    gcol_t dot = stale ? G_RD : lvl(worst, G_GR, G_AM, G_RD, 75, 90);
    if (!stale && g_cur.temp != MON_NA && g_tlvl(g_cur.temp) != G_GR) dot = g_tlvl(g_cur.temp);
    gfx_circle(15.f, 17.f, 3.2f, dot, 255);
    gfx_text(&aa_bold10, 24, 17, PAGE_TITLES[page], G_FG, GA_LEFT | GA_VMID, 1);
    if (stale) {
        gfx_text(&aa_bold10, 232, 17, "NO SIGNAL", G_RD, GA_RIGHT | GA_VMID, 1);
    } else if (g_have_data) {
        char up[16];
        fmt_uptime(up, sizeof(up), g_cur.uptime);
        gfx_text(&aa_reg10, 232, 17, up, G_DIM, GA_RIGHT | GA_VMID, 0);
    }
}

static void g_ring(float cx, float cy, float r, float wd, int v, gcol_t col, const AaFont *big, float unit_dy) {
    char s[8];
    gfx_arc(cx, cy, r, wd, 0.f, 360.f, G_TRACK, 0);
    if (v > 0) gfx_arc(cx, cy, r, wd, -90.f, -90.f + 3.6f * (float)v, col, 1);
    snprintf(s, sizeof(s), "%d", v);
    gfx_text(big, (int)cx, (int)cy - (unit_dy > 0.f ? 2 : 0), s, G_FG, GA_CENTER | GA_VMID, 0);
    if (unit_dy > 0.f)
        gfx_text(&aa_reg9, (int)cx, (int)(cy + unit_dy), "%", G_DIM, GA_CENTER | GA_VMID, 0);
}

static void g_fan_icon(float cx, float cy) {
    for (int k = 0; k < 3; k++) {
        float a = (float)(k * 120 + 20);
        float t = a * 0.0174533f;
        gfx_ellipse(cx + 8.f * cosf(t), cy + 8.f * sinf(t), 9.f, 4.2f, a + 35.f, G_CY);
    }
    gfx_circle(cx, cy, 4.f, G_CARD, 255);
    gfx_circle(cx, cy, 1.8f, G_CY, 255);
}

static void g_page_overview(void) {
    char v[16];
    for (int i = 0; i < 2; i++) {
        int x0 = 8 + i * 116;
        int pct = i == 0 ? g_cur.cpu : g_cur.mem;
        gfx_rrect(x0, 32, 108, 110, 14, G_CARD);
        g_ring((float)(x0 + 54), 80.f, 34.f, 9.f, pct, g_lvl(pct, i == 0 ? G_CY : G_VI), &aa_bold20, 12.4f);
        gfx_text(&aa_bold10, x0 + 54, 128, i == 0 ? "CPU" : "MEM", G_DIM, GA_CENTER | GA_VMID, 0);
    }

    gfx_rrect(8, 150, 224, 38, 14, G_CARD);
    snprintf(v, sizeof(v), "%d%%", g_cur.disk);
    gfx_text(&aa_bold10, 20, 160, "DISK", G_DIM, GA_LEFT, 0);
    gfx_text(&aa_bold13, 220, 158, v, G_FG, GA_RIGHT, 0);
    gfx_hbar(20, 176, 200, 6, g_cur.disk, G_TRACK, g_lvl(g_cur.disk, G_GR));

    for (int i = 0; i < 2; i++) {
        int x0 = 8 + i * 116;
        gfx_rrect(x0, 196, 108, 32, 14, G_CARD);
        gfx_text(&aa_bold9, x0 + 14, 212, i == 0 ? "TEMP" : "FAN", G_DIM, GA_LEFT | GA_VMID, 0);
        if (i == 0) { fmt_temp(v, sizeof(v)); gfx_text(&aa_bold13, x0 + 96, 212, v, g_tlvl(g_cur.temp), GA_RIGHT | GA_VMID, 0); }
        else        { fmt_fan(v, sizeof(v), 0);  gfx_text(&aa_bold13, x0 + 96, 212, v, G_CY, GA_RIGHT | GA_VMID, 0); }
    }
}

static void g_page_load(void) {
    char v[8];
    for (int i = 0; i < 2; i++) {
        int y0 = 32 + i * 102;
        int pct = i == 0 ? g_cur.cpu : g_cur.mem;
        gfx_rrect(8, y0, 224, 96, 14, G_CARD);
        gfx_text(&aa_bold10, 20, y0 + 12, i == 0 ? "CPU" : "MEM", G_DIM, GA_LEFT | GA_VMID, 0);
        snprintf(v, sizeof(v), "%d%%", pct);
        gfx_text(&aa_bold18, 220, y0 + 14, v, G_FG, GA_RIGHT | GA_VMID, 0);
        gfx_chart(20, y0 + 30, 220, y0 + 86, i == 0 ? g_cpu_h : g_mem_h,
                  MONITOR_HIST, g_hist_n, 0, 0, 100, i == 0 ? G_CY : G_VI, 1.8f, 110, 1);
    }
}

static void g_page_thermal(void) {
    char v[16];
    gfx_rrect(8, 32, 224, 110, 14, G_CARD);
    const float cx = 120.f, cy = 120.f, r = 58.f;
    gfx_arc(cx, cy, r, 12.f, 180.f, 360.f, G_TRACK, 0);
    if (g_cur.temp != MON_NA) {
        float t = (float)(g_cur.temp - 20) / 80.f;
        if (t < 0.f) t = 0.f;
        if (t > 1.f) t = 1.f;
        if (t > 0.01f) gfx_arc(cx, cy, r, 12.f, 180.f, 180.f + 180.f * t, g_tlvl(g_cur.temp), 1);
    }
    fmt_temp(v, sizeof(v));
    gfx_text(&aa_bold26, 120, 102, v, G_FG, GA_CENTER | GA_VMID, 0);
    gfx_text(&aa_bold9, 120, 122, "TEMP", G_DIM, GA_CENTER | GA_VMID, 0);
    gfx_text(&aa_reg8, (int)(cx - r + 6), 132, "20", G_DIM, GA_CENTER | GA_VMID, 0);
    gfx_text(&aa_reg8, (int)(cx + r - 6), 132, "100", G_DIM, GA_CENTER | GA_VMID, 0);

    gfx_rrect(8, 150, 108, 78, 14, G_CARD);
    g_fan_icon(62.f, 180.f);
    fmt_fan(v, sizeof(v), 0);
    gfx_text(&aa_bold13, 62, 207, v, G_FG, GA_CENTER | GA_VMID, 0);
    gfx_text(&aa_reg8, 62, 219, "RPM", G_DIM, GA_CENTER | GA_VMID, 0);

    gfx_rrect(124, 150, 108, 78, 14, G_CARD);
    g_ring(178.f, 182.f, 22.f, 7.f, g_cur.disk, g_lvl(g_cur.disk, G_GR), &aa_bold14, 0.f);
    gfx_text(&aa_bold8, 178, 216, "DISK", G_DIM, GA_CENTER | GA_VMID, 0);
}

static void draw_gauge(int page, int stale) {
    gfx_fill(G_BG);
    g_header(page, stale);
    if (!g_have_data) {
        gfx_rrect(8, 32, 224, 110, 14, G_CARD);
        gfx_text(&aa_bold13, 120, 80, "Waiting for", G_FG, GA_CENTER | GA_VMID, 0);
        gfx_text(&aa_bold13, 120, 100, "server agent...", G_DIM, GA_CENTER | GA_VMID, 0);
    } else {
        switch (page) {
            case 0:  g_page_overview(); break;
            case 1:  g_page_load();     break;
            default: g_page_thermal();  break;
        }
    }
    if (page != 0) page_dots(page, 236, G_FG, G_TRACK, 1.8f, 8.f);
}

/* ------------------------------------------------------------------ */
void monitor_draw(int page, int stale) {
    page = clamp_i(page, 0, MONITOR_PAGES - 1);
    if (g_theme == 1) draw_gauge(page, stale);
    else              draw_minimal(page, stale);
}
