#ifndef _FACE_H_
#define _FACE_H_

/*
 * Eyes-mode faces. FACE_ORIGINAL keeps the original dot-and-bar look (drawn by
 * app.c); FACE_BUDDY is a full-colour character (buddy.c); the others are drawn here with the anti-aliased gfx layer. Every
 * style supports the same expressions, so the app only chooses a look.
 */

typedef enum { FACE_ORIGINAL, FACE_ROUND, FACE_OVAL, FACE_CAT, FACE_BUDDY, FACE_STYLES } FaceStyle;

typedef enum {
    EXPR_IDLE, EXPR_BLINK, EXPR_HAPPY, EXPR_LOVE,
    EXPR_TALK_OPEN,            /* mouth open; closed mouth is EXPR_IDLE */
    EXPR_WORRIED               /* brows + sweat drop: shown while the server has an alert */
} FaceExpr;

void face_set_style(int style);
int  face_style(void);

/* Case-insensitive name -> style, or -1. */
int  face_style_from_name(const char *name);

/* Draw onto the (already cleared, black) Paint framebuffer. `heart_on` toggles
 * the heart eyes during the LOVE animation. Does not push to the LCD. */
void face_draw(FaceExpr expr, int heart_on);

#endif
