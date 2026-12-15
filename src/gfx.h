#ifndef _GFX_H_
#define _GFX_H_

#include <stdint.h>
#include "aafont.h"

/*
 * Small anti-aliased drawing layer on top of the Paint framebuffer
 * (RGB565, scale 65, ROTATE_0). Coordinates are pixels; shape centres and
 * radii are floats so edges can be smoothed with per-pixel coverage.
 */

typedef uint16_t gcol_t;

/* 0xRRGGBB -> RGB565 */
#define C565(h) ((gcol_t)((((h) >> 8) & 0xF800) | (((h) >> 5) & 0x07E0) | (((h) >> 3) & 0x001F)))

/* Text alignment (horizontal | vertical flags) */
#define GA_LEFT    0
#define GA_RIGHT   1
#define GA_CENTER  2
#define GA_VMID    4      /* y is the vertical middle of the line box; default is its top */

void gfx_fill(gcol_t col);
void gfx_rect(int x, int y, int w, int h, gcol_t col);
void gfx_blend(int x, int y, gcol_t col, int alpha);          /* alpha 0..255 */
void gfx_rrect(int x, int y, int w, int h, int r, gcol_t col);
void gfx_circle(float cx, float cy, float r, gcol_t col, int alpha);

/* Ring segment. `r` is the OUTER radius; angles in degrees, 0 = 3 o'clock,
 * increasing clockwise. Round caps on both ends when `caps` is set. */
void gfx_arc(float cx, float cy, float r, float width,
             float a0, float a1, gcol_t col, int caps);

/* Filled ellipse with semi-axes ra (along `deg`) and rb. */
void gfx_ellipse(float cx, float cy, float ra, float rb, float deg, gcol_t col);

/* Rounded progress bar: track plus fill for pct 0..100. */
void gfx_hbar(int x, int y, int w, int h, int pct, gcol_t track, gcol_t fill);

/*
 * Line chart with a gradient fill under it.
 *   hist      : N samples, the last `nvalid` are real (right-aligned)
 *   zero_gap  : treat 0 as "no sample"
 *   fill_max  : peak alpha (0..255) of the fill at the top of the box
 *   dot       : mark the newest sample
 */
void gfx_chart(int x0, int y0, int x1, int y1,
               const uint8_t *hist, int n, int nvalid, int zero_gap,
               int vmin, int vmax, gcol_t col, float line_w,
               int fill_max, int dot);

/* Text. `spacing` is extra pixels between letters. Returns drawn width. */
int  gfx_text_width(const AaFont *f, const char *s, int spacing);
int  gfx_text(const AaFont *f, int x, int y, const char *s, gcol_t col, int align, int spacing);

#endif
