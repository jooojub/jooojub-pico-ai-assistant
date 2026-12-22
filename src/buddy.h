#ifndef _BUDDY_H_
#define _BUDDY_H_

#include "face.h"
#include "gfx.h"

/* The character style (FACE_BUDDY). Fills the whole framebuffer. */
void buddy_draw(FaceExpr expr, int heart_on, void (*heart)(int cx, int cy, gcol_t col));

/* Advance the idle animation (breathing, looking around); redraw afterwards. */
void buddy_step(void);

#endif
