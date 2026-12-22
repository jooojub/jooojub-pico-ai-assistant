#ifndef _SHOT_H_
#define _SHOT_H_

#include <stdbool.h>
#include <stdint.h>

/*
 * Send a framebuffer as text lines:
 *   SHOT BEGIN <w> <h>
 *   SHOT D <base64>        (repeated; each line decodes on its own)
 *   SHOT END <bytes>       (compressed size, to detect lost lines)
 *
 * The data is a PackBits-style run-length code over 16-bit pixels (RGB565, in
 * framebuffer byte order, high byte first). Control byte c:
 *   c < 128  : c + 1 literal pixels follow
 *   c >= 128 : the next pixel is repeated c - 126 times (2..129)
 *
 * `out` sends one line (without newline) and returns false to abort.
 */
typedef bool (*shot_line_fn)(const char *line);

bool shot_send(const uint16_t *fb, int w, int h, shot_line_fn out);

#endif
