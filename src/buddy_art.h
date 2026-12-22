#ifndef _BUDDY_ART_H_
#define _BUDDY_ART_H_

#include <stdint.h>

/* 240x240 frames, 4 bits per pixel (left pixel in the high nibble) with an
 * RGB565 palette. See tools/make_character.py. */
extern const uint16_t buddy_chair_pal[16], buddy_peek_pal[16];
extern const uint8_t  buddy_chair_px[240 * 240 / 2];      /* sitting on the chair, without eyes */
extern const uint8_t  buddy_peek_px[240 * 240 / 2];       /* peeking in with a clover */

#endif
