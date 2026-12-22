#include "buddy.h"
#include "buddy_art.h"
#include "GUI_Paint.h"

#define W 240
#define H 240
#define SLIDE  14                   /* frames the clover pose needs to come in */
#define NECK_Y 100                  /* rows above belong to the head */

#define INK    C565(0x08080B)
#define CREAM  C565(0xFAF6EB)
#define PINK   C565(0xF6B7B4)
#define HEART    C565(0xF0607A)
#define DROP   C565(0x74B4DC)

#define EYE_LX 78.4f                /* where the eyes were in the art */
#define EYE_LY 73.6f
#define EYE_RX 125.2f
#define EYE_RY 70.9f
#define EYE_R  4.5f

static int s_breath = 0;            /* 0 or 1 px the head is lowered */
static int s_step   = 0;
static int s_gaze   = 0;            /* horizontal shift of the eyes */
static int s_peek   = 0;            /* frames since the clover pose came in */

void buddy_step(void) {
    static const int8_t GAZE[] = { 0, 0, -3, -3, 0, 0, 0, 3, 3, 0 };
    s_step = (s_step + 1) % (int)sizeof(GAZE);
    s_breath ^= 1;
    s_gaze = GAZE[s_step];
}

/* Copy a frame. `dx` shifts it sideways (uncovered pixels become background);
 * rows above `head_rows` are lowered by `head_dy`. */
static void blit(const uint8_t *px, const uint16_t *pal, int dx, int head_rows, int head_dy) {
    uint16_t be[16];                                    /* framebuffer byte order */
    for (int i = 0; i < 16; i++) be[i] = (uint16_t)((pal[i] >> 8) | (pal[i] << 8));
    const uint16_t bg = (uint16_t)((CREAM >> 8) | (CREAM << 8));
    uint16_t *out = (uint16_t *)Paint.Image;
    for (int y = 0; y < H; y++) {
        int sy = y < head_rows ? y - head_dy : y;
        if (sy < 0) sy = 0;
        const uint8_t *row = px + sy * (W / 2);
        for (int x = 0; x < W; x++) {
            int sx = x - dx;
            *out++ = (sx < 0 || sx >= W) ? bg : be[(sx & 1) ? row[sx >> 1] & 15 : row[sx >> 1] >> 4];
        }
    }
}

static void eyes(float dx, float dy) {
    gfx_circle(EYE_LX + dx, EYE_LY + dy, EYE_R, INK, 255);
    gfx_circle(EYE_RX + dx, EYE_RY + dy, EYE_R, INK, 255);
}

static void blush(float dy) {
    gfx_ellipse(71, 87 + dy, 7, 4, 0, PINK);
    gfx_ellipse(140, 85 + dy, 7, 4, 0, PINK);
}

void buddy_draw(FaceExpr ex, int heart_on, void (*heart)(int, int, gcol_t)) {
    if (ex == EXPR_HAPPY) {
        /* slides in from the left, then sways a little */
        int left = SLIDE - s_peek, dx;
        if (left > 0) { dx = -(150 * left * left) / (SLIDE * SLIDE); }
        else          { int t = (s_peek - SLIDE) % 48; dx = -(t < 24 ? t : 48 - t) / 4; }
        s_peek = s_peek < SLIDE + 47 ? s_peek + 1 : SLIDE;
        blit(buddy_peek_px, buddy_peek_pal, dx, 0, 0);
        return;
    }
    s_peek = 0;

    /* The character has no mouth: it nods while it talks. */
    int down = ex == EXPR_TALK_OPEN ? s_breath + 3 : s_breath;
    float dy = (float)down;
    blit(buddy_chair_px, buddy_chair_pal, 0, NECK_Y, down);
    switch (ex) {
    case EXPR_BLINK:
        gfx_ellipse(EYE_LX + s_gaze, EYE_LY + dy, 5.5f, 1.5f, 0, INK);
        gfx_ellipse(EYE_RX + s_gaze, EYE_RY + dy, 5.5f, 1.5f, 0, INK);
        break;
    case EXPR_LOVE:
        eyes(0, dy);
        blush(dy);
        heart(heart_on ? 208 : 206, heart_on ? 44 : 54, HEART);
        break;
    case EXPR_TALK_OPEN:
        eyes(0, dy);
        break;
    case EXPR_WORRIED:
        eyes(s_gaze, dy);
        gfx_ellipse(76, 60 + dy, 8, 2.1f, -20, INK);
        gfx_ellipse(127, 57 + dy, 8, 2.1f, 20, INK);
        gfx_circle(168, 58 + dy, 6, DROP, 255);
        gfx_ellipse(168, 50 + dy, 8, 3.4f, 90, DROP);
        break;
    default:
        eyes(s_gaze, dy);
        break;
    }
}
