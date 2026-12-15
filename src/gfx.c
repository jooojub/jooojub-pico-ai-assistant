#include "gfx.h"
#include "GUI_Paint.h"
#include <math.h>
#include <string.h>

#define SW 240
#define SH 240

/* ------------------------------------------------------------------ */
/* Pixels                                                              */
/* ------------------------------------------------------------------ */
static inline uint8_t *pix(int x, int y) {
    return Paint.Image + (uint32_t)y * Paint.WidthByte + (uint32_t)x * 2;
}

static inline gcol_t get_px(const uint8_t *p) { return (gcol_t)((p[0] << 8) | p[1]); }
static inline void   put_px(uint8_t *p, gcol_t c) { p[0] = (uint8_t)(c >> 8); p[1] = (uint8_t)c; }

/* fg over bg with alpha 0..32 (5-bit), the classic RGB565 packed blend */
static inline gcol_t mix565(gcol_t fg, gcol_t bg, uint32_t a32) {
    uint32_t f = ((uint32_t)fg | ((uint32_t)fg << 16)) & 0x07E0F81Fu;
    uint32_t b = ((uint32_t)bg | ((uint32_t)bg << 16)) & 0x07E0F81Fu;
    uint32_t r = ((((f - b) * a32) >> 5) + b) & 0x07E0F81Fu;
    return (gcol_t)(r | (r >> 16));
}

void gfx_blend(int x, int y, gcol_t col, int alpha) {
    if ((unsigned)x >= SW || (unsigned)y >= SH || alpha <= 0) return;
    uint8_t *p = pix(x, y);
    if (alpha >= 250) { put_px(p, col); return; }
    put_px(p, mix565(col, get_px(p), (uint32_t)(alpha + 4) >> 3));
}

void gfx_fill(gcol_t col) { gfx_rect(0, 0, SW, SH, col); }

void gfx_rect(int x, int y, int w, int h, gcol_t col) {
    int x1 = x + w, y1 = y + h;
    if (x < 0) x = 0;
    if (y < 0) y = 0;
    if (x1 > SW) x1 = SW;
    if (y1 > SH) y1 = SH;
    for (int yy = y; yy < y1; yy++) {
        uint8_t *p = pix(x, yy);
        for (int xx = x; xx < x1; xx++, p += 2) put_px(p, col);
    }
}

static inline int cov255(float d) {         /* d = signed distance, <0 inside */
    float c = 0.5f - d;
    if (c <= 0.f) return 0;
    if (c >= 1.f) return 255;
    return (int)(c * 255.f);
}

/* ------------------------------------------------------------------ */
/* Shapes                                                              */
/* ------------------------------------------------------------------ */
void gfx_rrect(int x, int y, int w, int h, int r, gcol_t col) {
    if (w <= 0 || h <= 0) return;
    if (r * 2 > h) r = h / 2;
    if (r * 2 > w) r = w / 2;
    for (int j = 0; j < h; j++) {
        int dy = j < r ? r - 1 - j : (j >= h - r ? j - (h - r) : -1);
        if (dy < 0) { gfx_rect(x, y + j, w, 1, col); continue; }
        gfx_rect(x + r, y + j, w - 2 * r, 1, col);
        float py = (float)dy + 0.5f;
        for (int i = 0; i < r; i++) {
            float px = (float)(r - i) - 0.5f;
            float d2 = px * px + py * py;
            int a;
            if (d2 <= (float)((r - 1) * (r - 1))) a = 255;
            else a = cov255(sqrtf(d2) - (float)r);
            if (a > 0) {
                gfx_blend(x + i, y + j, col, a);
                gfx_blend(x + w - 1 - i, y + j, col, a);
            }
        }
    }
}

void gfx_circle(float cx, float cy, float r, gcol_t col, int alpha) {
    int x0 = (int)floorf(cx - r - 1.f), x1 = (int)ceilf(cx + r + 1.f);
    int y0 = (int)floorf(cy - r - 1.f), y1 = (int)ceilf(cy + r + 1.f);
    float lim = (r + 1.f) * (r + 1.f);
    for (int y = y0; y <= y1; y++) {
        float dy = (float)y + 0.5f - cy;
        for (int x = x0; x <= x1; x++) {
            float dx = (float)x + 0.5f - cx;
            float d2 = dx * dx + dy * dy;
            if (d2 > lim) continue;
            int a = cov255(sqrtf(d2) - r) * alpha / 255;
            gfx_blend(x, y, col, a);
        }
    }
}

void gfx_arc(float cx, float cy, float r, float width,
             float a0, float a1, gcol_t col, int caps) {
    float ro = r, ri = r - width;
    float sweep = a1 - a0;
    int full = sweep >= 359.99f;
    int x0 = (int)floorf(cx - ro - 1.f), x1 = (int)ceilf(cx + ro + 1.f);
    int y0 = (int)floorf(cy - ro - 1.f), y1 = (int)ceilf(cy + ro + 1.f);
    float hi2 = (ro + 1.f) * (ro + 1.f);
    float lo = ri - 1.f;
    float lo2 = lo > 0.f ? lo * lo : -1.f;

    for (int y = y0; y <= y1; y++) {
        float dy = (float)y + 0.5f - cy;
        for (int x = x0; x <= x1; x++) {
            float dx = (float)x + 0.5f - cx;
            float d2 = dx * dx + dy * dy;
            if (d2 > hi2 || d2 < lo2) continue;
            float d = sqrtf(d2);
            float c = fminf(ro + 0.5f - d, d - ri + 0.5f);
            if (c <= 0.f) continue;
            if (c > 1.f) c = 1.f;
            if (!full) {
                float ang = atan2f(dy, dx) * 57.29578f - a0;
                while (ang < 0.f)    ang += 360.f;
                while (ang >= 360.f) ang -= 360.f;
                if (ang > sweep) continue;
            }
            gfx_blend(x, y, col, (int)(c * 255.f));
        }
    }
    if (caps && !full) {
        float rc = r - width * 0.5f, hw = width * 0.5f;
        float t0 = a0 * 0.0174533f, t1 = a1 * 0.0174533f;
        gfx_circle(cx + rc * cosf(t0), cy + rc * sinf(t0), hw, col, 255);
        gfx_circle(cx + rc * cosf(t1), cy + rc * sinf(t1), hw, col, 255);
    }
}

void gfx_ellipse(float cx, float cy, float ra, float rb, float deg, gcol_t col) {
    float t = deg * 0.0174533f, ct = cosf(t), st = sinf(t);
    float m = ra > rb ? ra : rb, mn = ra < rb ? ra : rb;
    int x0 = (int)floorf(cx - m - 1.f), x1 = (int)ceilf(cx + m + 1.f);
    int y0 = (int)floorf(cy - m - 1.f), y1 = (int)ceilf(cy + m + 1.f);
    for (int y = y0; y <= y1; y++) {
        float dy = (float)y + 0.5f - cy;
        for (int x = x0; x <= x1; x++) {
            float dx = (float)x + 0.5f - cx;
            float u = (dx * ct + dy * st) / ra;
            float v = (-dx * st + dy * ct) / rb;
            float e = sqrtf(u * u + v * v);
            if (e > 1.f + 1.5f / mn) continue;
            gfx_blend(x, y, col, cov255((e - 1.f) * mn));
        }
    }
}

void gfx_hbar(int x, int y, int w, int h, int pct, gcol_t track, gcol_t fill) {
    gfx_rrect(x, y, w, h, h / 2, track);
    if (pct <= 0) return;
    int fw = w * pct / 100;
    if (fw < h) fw = h;
    gfx_rrect(x, y, fw, h, h / 2, fill);
}

/* ------------------------------------------------------------------ */
/* Chart                                                               */
/* ------------------------------------------------------------------ */
typedef struct {
    const uint8_t *h;
    int   first;            /* index of the first real sample */
    int   n;
    float y0, y1, vmin, span;
} ChartCtx;

static float sample_at(const ChartCtx *c, float t) {
    if (t < (float)c->first) t = (float)c->first;
    if (t > (float)(c->n - 1)) t = (float)(c->n - 1);
    int i = (int)t;
    if (i >= c->n - 1) return (float)c->h[c->n - 1];
    float fr = t - (float)i;
    return (float)c->h[i] + ((float)c->h[i + 1] - (float)c->h[i]) * fr;
}

static float value_y(const ChartCtx *c, float v) {
    float k = (v - c->vmin) / c->span;
    if (k < 0.f) k = 0.f;
    if (k > 1.f) k = 1.f;
    return c->y1 - (c->y1 - c->y0) * k;
}

static inline float clamp01(float v) { return v < 0.f ? 0.f : (v > 1.f ? 1.f : v); }

void gfx_chart(int x0, int y0, int x1, int y1,
               const uint8_t *hist, int n, int nvalid, int zero_gap,
               int vmin, int vmax, gcol_t col, float line_w,
               int fill_max, int dot) {
    if (nvalid < 2 || x1 <= x0 || y1 <= y0) return;
    ChartCtx c = { hist, n - nvalid, n, (float)y0, (float)y1, (float)vmin, (float)(vmax - vmin) };
    int W = x1 - x0, H = y1 - y0;
    float step = (float)(n - 1) / (float)W;

    /* vertical fade of the fill, strongest at the top of the box */
    static uint8_t fade[128];
    int fh = H < 128 ? H : 127;
    for (int r = 0; r <= fh; r++) {
        float t = (float)r / (float)(H > 0 ? H : 1);
        fade[r] = (uint8_t)(fill_max * powf(1.f - t, 1.3f));
    }

    for (int cx = 0; cx <= W; cx++) {
        float t = (float)cx * step;
        int i = (int)t;
        if (i >= n - 1) i = n - 2;
        if (i < c.first) continue;
        if (zero_gap && (hist[i] == 0 || hist[i + 1] == 0)) continue;

        float yc = value_y(&c, sample_at(&c, t));
        float ya = value_y(&c, sample_at(&c, t - 0.5f * step));
        float yb = value_y(&c, sample_at(&c, t + 0.5f * step));
        float lo = fminf(ya, yb) - line_w * 0.5f;
        float hi = fmaxf(ya, yb) + line_w * 0.5f;
        if (hi - lo < line_w) { float m = 0.5f * (hi + lo); lo = m - line_w * 0.5f; hi = m + line_w * 0.5f; }
        int x = x0 + cx;

        /* fill under the line */
        if (fill_max > 0) {
            for (int y = (int)yc; y < y1; y++) {
                float cv = clamp01((float)(y + 1) - yc);
                int row = y - y0; if (row < 0) row = 0; if (row > fh) row = fh;
                gfx_blend(x, y, col, (int)((float)fade[row] * cv));
            }
        }
        /* the line itself */
        for (int y = (int)floorf(lo); y <= (int)floorf(hi); y++) {
            float cv = clamp01(fminf((float)(y + 1), hi) - fmaxf((float)y, lo));
            gfx_blend(x, y, col, (int)(cv * 255.f));
        }
    }

    if (dot && !(zero_gap && hist[n - 1] == 0)) {
        float y = value_y(&c, (float)hist[n - 1]);
        gfx_circle((float)x1, y, 5.f, col, 70);
        gfx_circle((float)x1, y, 2.6f, col, 255);
    }
}

/* ------------------------------------------------------------------ */
/* Text                                                                */
/* ------------------------------------------------------------------ */
static const AaGlyph *glyph_of(const AaFont *f, unsigned char ch) {
    if (ch < f->first || ch > f->last) return NULL;
    return &f->glyphs[ch - f->first];
}

int gfx_text_width(const AaFont *f, const char *s, int spacing) {
    int w = 0, n = 0;
    for (; *s; s++) {
        const AaGlyph *g = glyph_of(f, (unsigned char)*s);
        if (!g) continue;
        w += g->adv + spacing;
        n++;
    }
    return n ? w - spacing : 0;
}

int gfx_text(const AaFont *f, int x, int y, const char *s, gcol_t col, int align, int spacing) {
    int w = gfx_text_width(f, s, spacing);
    switch (align & 3) {
        case GA_RIGHT:  x -= w;     break;
        case GA_CENTER: x -= w / 2; break;
        default: break;
    }
    if (align & GA_VMID) y -= f->height / 2;

    int pen = x;
    for (; *s; s++) {
        const AaGlyph *g = glyph_of(f, (unsigned char)*s);
        if (!g) continue;
        const uint8_t *bm = f->bmp + g->off;
        for (int j = 0; j < g->h; j++) {
            int py = y + g->y + j;
            if ((unsigned)py >= SH) { bm += g->w; continue; }
            for (int i = 0; i < g->w; i++) {
                uint8_t a = bm[i];
                if (a) gfx_blend(pen + g->x + i, py, col, a);
            }
            bm += g->w;
        }
        pen += g->adv + spacing;
    }
    return w;
}
