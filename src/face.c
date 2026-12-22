#include "face.h"
#include "buddy.h"
#include "gfx.h"
#include <math.h>
#include <string.h>
#include <strings.h>

#define WHITE_C  C565(0xFFFFFF)
#define BLACK_C  C565(0x000000)
#define BLUSH_LO C565(0x5F353D)    /* pink at ~37 % over black */
#define BLUSH_HI C565(0x8C4F59)    /* pink at ~55 % over black */
#define HEART_C  C565(0xFF5073)
#define DROP_C   C565(0x78BEFF)

#define EYE_Y 110
#define EYE_LX 68
#define EYE_RX 172

static int g_style = FACE_ORIGINAL;

void face_set_style(int s) { if (s >= 0 && s < FACE_STYLES) g_style = s; }
int  face_style(void) { return g_style; }

int face_style_from_name(const char *n) {
    static const char *names[FACE_STYLES] = { "ORIGINAL", "ROUND", "OVAL", "CAT", "BUDDY" };
    for (int i = 0; i < FACE_STYLES; i++)
        if (strcasecmp(n, names[i]) == 0) return i;
    return -1;
}

/* ------------------------------------------------------------------ */
/* Heart: anti-aliased coverage mask, built once from the implicit     */
/* heart curve (x²+y²-1)³ = x²y³ and then blitted with alpha.          */
/* ------------------------------------------------------------------ */
#define HM_W 56
#define HM_H 57
static uint8_t g_heart[HM_W * HM_H];
static int     g_heart_ready = 0;

static void heart_build(void) {
    const float k = HM_W / 2.4f;                 /* pixels per unit */
    const int   half = HM_W / 2;
    for (int py = 0; py < HM_H; py++) {
        for (int px = 0; px < half; px++) {
            int hit = 0;
            for (int sy = 0; sy < 3; sy++) {
                for (int sx = 0; sx < 3; sx++) {
                    float x = (px + (sx + 0.5f) / 3 - half) / k;       /* left half: x <= 0 */
                    float y = -((py + (sy + 0.5f) / 3 - HM_H / 2.0f) / k) + 0.08f;
                    float a = x * x + y * y - 1.0f;
                    if (a * a * a - x * x * y * y * y <= 0.0f) hit++;
                }
            }
            uint8_t v = (uint8_t)(hit * 255 / 9);
            g_heart[py * HM_W + px] = v;
            g_heart[py * HM_W + (HM_W - 1 - px)] = v;
        }
    }
    g_heart_ready = 1;
}

static void heart(int cx, int cy, gcol_t col) {
    if (!g_heart_ready) heart_build();
    int x0 = cx - HM_W / 2, y0 = cy - HM_H / 2;
    for (int py = 0; py < HM_H; py++)
        for (int px = 0; px < HM_W; px++) {
            uint8_t a = g_heart[py * HM_W + px];
            if (a) gfx_blend(x0 + px, y0 + py, col, a);
        }
}

/* ------------------------------------------------------------------ */
/* Pieces                                                              */
/* ------------------------------------------------------------------ */
static void eye_open(int cx, int cy) {
    switch (g_style) {
    case FACE_OVAL:  gfx_ellipse(cx, cy + 4, 15, 11, 90, WHITE_C); break;
    case FACE_ORIGINAL: gfx_circle(cx, cy - 2, 7, WHITE_C, 255); break;
    default:         gfx_circle(cx, cy - 2, g_style == FACE_CAT ? 10 : 11, WHITE_C, 255); break;
    }
}

static void eye_blink(int cx, int cy) {
    gfx_ellipse(cx, cy + 4, 12, 3.5f, 0, WHITE_C);
}

static void eye_happy(int cx, int cy) {            /* ^ shape */
    gfx_arc(cx, cy + 12, 15, 6, 215, 325, WHITE_C, 1);
}

static void blush(gcol_t col) {
    if (g_style == FACE_ROUND || g_style == FACE_ORIGINAL) return;
    gfx_ellipse(41, 152, 14, 7, 0, col);
    gfx_ellipse(199, 152, 14, 7, 0, col);
}

static void mouth_smile(void) {
    switch (g_style) {
    case FACE_ROUND: gfx_arc(120, 128, 17, 5, 35, 145, WHITE_C, 1); break;
    case FACE_OVAL:  gfx_arc(120, 134, 12, 4.5f, 30, 150, WHITE_C, 1); break;
    case FACE_CAT:
        gfx_arc(111, 130, 10, 4, 5, 175, WHITE_C, 1);
        gfx_arc(129, 130, 10, 4, 5, 175, WHITE_C, 1);
        break;
    default: gfx_arc(120, 130, 14, 4.5f, 30, 150, WHITE_C, 1); break;
    }
}

static void mouth_open(void) {
    gfx_ellipse(120, 142, 12, 9, 0, WHITE_C);
}

static void mouth_happy(void) {
    gfx_circle(120, 142, 13, WHITE_C, 255);
    gfx_rect(100, 126, 40, 16, BLACK_C);            /* keep the lower half: a "D" smile */
}

static void worry_extras(void) {
    gfx_ellipse(64, 80, 19, 3.2f, 11, WHITE_C);
    gfx_ellipse(176, 80, 19, 3.2f, -11, WHITE_C);
    gfx_arc(120, 176, 12, 4.5f, 215, 325, WHITE_C, 1);          /* small frown */
    gfx_circle(207, 94, 7, DROP_C, 255);                         /* sweat drop */
    gfx_ellipse(207, 84, 10, 4.2f, 90, DROP_C);
}

/* ------------------------------------------------------------------ */
void face_draw(FaceExpr ex, int heart_on) {
    if (g_style == FACE_BUDDY) { buddy_draw(ex, heart_on, heart); return; }
    switch (ex) {
    case EXPR_BLINK:
        eye_blink(EYE_LX, EYE_Y); eye_blink(EYE_RX, EYE_Y);
        blush(BLUSH_LO); mouth_smile();
        break;
    case EXPR_HAPPY:
        eye_happy(EYE_LX, EYE_Y); eye_happy(EYE_RX, EYE_Y);
        blush(BLUSH_HI); mouth_happy();
        break;
    case EXPR_LOVE:
        if (heart_on) { heart(EYE_LX, EYE_Y, HEART_C); heart(EYE_RX, EYE_Y, HEART_C); }
        else          { eye_open(EYE_LX, EYE_Y); eye_open(EYE_RX, EYE_Y); }
        blush(BLUSH_HI); mouth_smile();
        break;
    case EXPR_TALK_OPEN:
        eye_open(EYE_LX, EYE_Y); eye_open(EYE_RX, EYE_Y);
        blush(BLUSH_LO); mouth_open();
        break;
    case EXPR_WORRIED:
        eye_open(EYE_LX, EYE_Y + 4); eye_open(EYE_RX, EYE_Y + 4);
        worry_extras();
        break;
    case EXPR_IDLE:
    default:
        eye_open(EYE_LX, EYE_Y); eye_open(EYE_RX, EYE_Y);
        blush(BLUSH_LO); mouth_smile();
        break;
    }
}
