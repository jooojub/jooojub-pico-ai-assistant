#include "app.h"
#include "DEV_Config.h"
#include "LCD_1in3.h"
#include "GUI_Paint.h"
#include "monitor.h"
#include "face.h"
#include "buddy.h"
#include "net.h"
#include "shot.h"
#include <stdlib.h>
#include <string.h>
#include <strings.h>
#include <stdio.h>
#include "pico/stdlib.h"
#include "pico/time.h"

/*
 * Face proportions ported from StackChan (320x240) to our 240x240 LCD.
 * Horizontal scale: 0.75  |  Vertical scale: 1.0 (same height)
 * Origin: display center (120, 120)
 */

/* Buttons (active low, internal pull-up) */
#define BTN_A     15   /* KEY_A — toggle display mode (eyes <-> monitor) */
#define BTN_B     17   /* KEY_B — eyes: shy / love; monitor: next theme  */
#define BTN_X     19   /* KEY_X — eyes mode: happy                       */
#define BTN_Y     21   /* KEY_Y — eyes mode: talk                        */
#define JOY_LEFT  16   /* monitor mode: previous page                    */
#define JOY_RIGHT 20   /* monitor mode: next page                        */

/* Eyes: StackChan offset (±70, -16) scaled × 0.75 */
#define EYE_LEFT_X      68
#define EYE_RIGHT_X     172
#define EYE_Y           104
#define EYE_R            7

/* Mouth neutral: StackChan weight=0, 90×6 scaled × 0.75 */
#define MOUTH_X1        86
#define MOUTH_X2        154
#define MOUTH_Y1        143
#define MOUTH_Y2        149
/* Mouth open: same width as closed, extends down, bottom corners r=12 */
#define MOUTH_OPEN_Y2   165
#define MOUTH_OPEN_R    12

/* Shy decorator: StackChan offset (±108, 28) scaled × 0.75 */
#define SHY_LEFT_X      39
#define SHY_RIGHT_X     201
#define SHY_Y           148

/* Heart decorator: StackChan offset (108, -70) scaled × 0.75 */
#define HEART_X         201
#define HEART_Y          50
#define HEART_S          12

/* Colors */
#define PINK    0xFD56   /* blush pink  */
#define RED     0xF800   /* heart red   */

/* Speech bubble — StackChan style: pill shape + upward arrow */
#define BUBBLE_X1        10
#define BUBBLE_X2       230
#define BUBBLE_Y1       182   /* top of rounded rect */
#define BUBBLE_Y2       232   /* 50 px tall, matching StackChan 52 px */
#define BUBBLE_R        12    /* corner radius */
#define BUBBLE_ARROW_CX 150   /* arrow x: proportional to StackChan's 200/320 × 240 */
#define BUBBLE_ARROW_H   10   /* arrow height (apex to base) */
#define BUBBLE_ARROW_HW   9   /* arrow half-width at base */
#define SCROLL_PX         3   /* pixels scrolled per TALK_PHASE */

/* Timing */
#define BLINK_INTERVAL_MS   3000
#define BLINK_CLOSE_MS       150
#define BUDDY_STEP_MS        800   /* breathing / looking around */
#define TALK_CYCLES            5
#define TALK_PHASE_MS        120
#define LOVE_BLINK_MS        400
#define LOVE_BLINKS            3
#define HAPPY_DURATION_MS   8000
#define LOOP_DELAY_MS         16
#define STATS_STALE_MS     10000   /* no STATS for this long => "NO SIGNAL" */

typedef enum { STATE_IDLE, STATE_TALKING, STATE_LOVE, STATE_HAPPY } AppState;
typedef enum { MODE_EYES, MODE_MONITOR } DisplayMode;

static UWORD *g_img;
static char g_talk_text[256]  = "Hello world";
static char g_happy_text[256] = "Hello! I am your AI assistant. Nice to meet you today!";

/* Serial command state — shared between parser and main loop */
typedef enum {
    CMD_NONE, CMD_TALK, CMD_LOVE, CMD_HAPPY, CMD_IDLE,
    CMD_MODE_EYES, CMD_MODE_MONITOR, CMD_PAGE, CMD_THEME, CMD_FACE, CMD_WORRY
} PendingCmd;
#define CMD_QUEUE 8
static struct { PendingCmd cmd; char arg[256]; } g_queue[CMD_QUEUE];
static int  g_q_head = 0, g_q_len = 0;
static char g_pending_arg[256] = {0};      /* argument of the command being handled */

static void push_cmd(PendingCmd cmd, const char *arg) {
    if (g_q_len == CMD_QUEUE) return;
    int i = (g_q_head + g_q_len++) % CMD_QUEUE;
    g_queue[i].cmd = cmd;
    snprintf(g_queue[i].arg, sizeof(g_queue[i].arg), "%s", arg);
}

static PendingCmd pop_cmd(void) {
    if (g_q_len == 0) return CMD_NONE;
    int i = g_q_head;
    g_q_head = (g_q_head + 1) % CMD_QUEUE;
    g_q_len--;
    memcpy(g_pending_arg, g_queue[i].arg, sizeof(g_pending_arg));
    return g_queue[i].cmd;
}

/* Monitor data bookkeeping (written by poll_serial, read by main loop) */
static uint32_t g_last_stats_ms = 0;
static int      g_stats_dirty   = 0;
static int      g_worried       = 0;   /* WORRY 1: idle face shows the worried expression */

/* ------------------------------------------------------------------ */
/* Integer sqrt (Babylonian)                                           */
/* ------------------------------------------------------------------ */
static int isqrt_i(int n) {
    if (n <= 0) return 0;
    int x = n, y = (x + 1) / 2;
    while (y < x) { x = y; y = (x + n / x) / 2; }
    return x;
}

/* ------------------------------------------------------------------ */
/* Heart: two circles for bumps (V-notch gap at top) + V tip.        */
/* V starts at dy_vs (before circle bottom) to avoid abrupt          */
/* narrowing at the circle edge. dy/8 tilt leans it clockwise.       */
/* ------------------------------------------------------------------ */
static void fill_heart(int cx, int cy, int s, UWORD color) {
    int r      = s / 2;
    int dy_vs  = -(r / 3);
    int ly_vs  = dy_vs + r;
    int sq_vs  = r * r - ly_vs * ly_vs;
    int hw_vs  = r + (sq_vs > 0 ? isqrt_i(sq_vs) : 0);
    int v_span = s - dy_vs;

    for (int dy = -s; dy <= s; dy++) {
        int ccx = cx + dy / 4;
        int ly  = dy + r;
        if (dy < -r) {
            int sq = r * r - ly * ly;
            if (sq < 0) continue;
            int dx = isqrt_i(sq);
            Paint_DrawLine(ccx - r - dx, cy + dy, ccx - r + dx, cy + dy,
                           color, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
            Paint_DrawLine(ccx + r - dx, cy + dy, ccx + r + dx, cy + dy,
                           color, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        } else if (dy <= dy_vs) {
            int sq = r * r - ly * ly;
            if (sq < 0) continue;
            int dx = isqrt_i(sq);
            Paint_DrawLine(ccx - r - dx, cy + dy, ccx + r + dx, cy + dy,
                           color, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        } else {
            int w = hw_vs * (s - dy) / v_span;
            if (w <= 0) break;
            Paint_DrawLine(ccx - w, cy + dy, ccx + w, cy + dy,
                           color, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        }
    }
}

/* ------------------------------------------------------------------ */
/* Rounded-rectangle fill (scanline, inclusive y bounds).             */
/* Fixes Paint_DrawRectangle's exclusive-Yend issue for corners.      */
/* ------------------------------------------------------------------ */
static void draw_rounded_rect_filled(int x1, int y1, int x2, int y2, int r, UWORD color) {
    for (int y = y1; y <= y2; y++) {
        int xl, xr;
        if (y < y1 + r) {
            int dy = y1 + r - y;
            int dx = isqrt_i(r * r - dy * dy);
            xl = x1 + r - dx;  xr = x2 - r + dx;
        } else if (y > y2 - r) {
            int dy = y - (y2 - r);
            int dx = isqrt_i(r * r - dy * dy);
            xl = x1 + r - dx;  xr = x2 - r + dx;
        } else {
            xl = x1;  xr = x2;
        }
        if (xl <= xr)
            Paint_DrawLine(xl, y, xr, y, color, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
    }
}

/* ------------------------------------------------------------------ */
/* Eyes                                                                */
/* ------------------------------------------------------------------ */
static void draw_eyes_open(void) {
    Paint_DrawCircle(EYE_LEFT_X,  EYE_Y, EYE_R, WHITE, DOT_PIXEL_1X1, DRAW_FILL_FULL);
    Paint_DrawCircle(EYE_RIGHT_X, EYE_Y, EYE_R, WHITE, DOT_PIXEL_1X1, DRAW_FILL_FULL);
}

/* Blink: eyelid closes from top (thin line = fully closed) */
static void draw_eyes_closed(void) {
    Paint_DrawLine(EYE_LEFT_X  - EYE_R, EYE_Y, EYE_LEFT_X  + EYE_R, EYE_Y,
                   WHITE, DOT_PIXEL_2X2, LINE_STYLE_SOLID);
    Paint_DrawLine(EYE_RIGHT_X - EYE_R, EYE_Y, EYE_RIGHT_X + EYE_R, EYE_Y,
                   WHITE, DOT_PIXEL_2X2, LINE_STYLE_SOLID);
}

/*
 * Happy: keep top 70 % of eye circle.
 * StackChan Happy → weight 72, rotation 155° → eyelid covers ~28 % from top,
 * container rotated so "top" becomes lower edge → net effect: bottom 30 % erased.
 */
static void draw_eyes_happy(void) {
    draw_eyes_open();
    /* erase bottom 30 % (= 6 px for r=10) */
    int erase_y = EYE_Y + EYE_R - (EYE_R * 2 * 30) / 100;
    Paint_DrawRectangle(EYE_LEFT_X  - EYE_R - 1, erase_y,
                        EYE_LEFT_X  + EYE_R + 1, EYE_Y + EYE_R + 1,
                        BLACK, DOT_PIXEL_1X1, DRAW_FILL_FULL);
    Paint_DrawRectangle(EYE_RIGHT_X - EYE_R - 1, erase_y,
                        EYE_RIGHT_X + EYE_R + 1, EYE_Y + EYE_R + 1,
                        BLACK, DOT_PIXEL_1X1, DRAW_FILL_FULL);
}

/* ------------------------------------------------------------------ */
/* Mouth                                                               */
/* ------------------------------------------------------------------ */
static void draw_mouth_closed(void) {
    /* StackChan weight=0: 90×6 flat bar */
    for (int y = MOUTH_Y1; y <= MOUTH_Y2; y++)
        Paint_DrawLine(MOUTH_X1, y, MOUTH_X2, y, WHITE, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
}

static void draw_mouth_open(void) {
    /* Same width as closed, rounded all four corners */
    draw_rounded_rect_filled(MOUTH_X1, MOUTH_Y1, MOUTH_X2, MOUTH_OPEN_Y2, MOUTH_OPEN_R, WHITE);
}

/* ------------------------------------------------------------------ */
/* Shy decorator: 3 diagonal brush-stroke lines per cheek             */
/* Approximates StackChan's decorator_shy (39×18 px brush marks)      */
/* ------------------------------------------------------------------ */
static void draw_shy(void) {
    for (int i = 0; i < 3; i++) {
        int y = SHY_Y - 4 + i * 5;
        /* left cheek: strokes slant toward center (/ direction) */
        Paint_DrawLine(SHY_LEFT_X - 7, y + 3,
                       SHY_LEFT_X + 7, y - 3,
                       PINK, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        /* right cheek: mirror (\ direction) */
        Paint_DrawLine(SHY_RIGHT_X + 7, y + 3,
                       SHY_RIGHT_X - 7, y - 3,
                       PINK, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
    }
}

/* ------------------------------------------------------------------ */
/* Speech bubble: pill-shaped white box + upward triangle arrow       */
/* Inspired by StackChan's DefaultSpeechBubble (LV_RADIUS_CIRCLE +   */
/* default_bubble_arrow image at offset +40 right of center).         */
/* ------------------------------------------------------------------ */
static void draw_speech_bubble(void) {
    if (face_style() == FACE_BUDDY)         /* light background: give the bubble an outline */
    {
        for (int i = 0; i <= BUBBLE_ARROW_H; i++) {
            int w = i * BUBBLE_ARROW_HW / BUBBLE_ARROW_H + 2, y = BUBBLE_Y1 - BUBBLE_ARROW_H + i - 2;
            Paint_DrawLine(BUBBLE_ARROW_CX - w, y, BUBBLE_ARROW_CX + w, y, BLACK, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
        }
        draw_rounded_rect_filled(BUBBLE_X1 - 2, BUBBLE_Y1 - 2, BUBBLE_X2 + 2, BUBBLE_Y2 + 2, BUBBLE_R + 2, BLACK);
    }
    /* Arrow: filled triangle pointing up at BUBBLE_ARROW_CX */
    for (int i = 0; i <= BUBBLE_ARROW_H; i++) {
        int w = i * BUBBLE_ARROW_HW / BUBBLE_ARROW_H;
        int y = BUBBLE_Y1 - BUBBLE_ARROW_H + i;
        Paint_DrawLine(BUBBLE_ARROW_CX - w, y, BUBBLE_ARROW_CX + w, y,
                       WHITE, DOT_PIXEL_1X1, LINE_STYLE_SOLID);
    }
    /* Pill: scanline-based rounded rect (avoids Rectangle exclusive-Yend bug) */
    draw_rounded_rect_filled(BUBBLE_X1, BUBBLE_Y1, BUBBLE_X2, BUBBLE_Y2, BUBBLE_R, WHITE);
}

/* ------------------------------------------------------------------ */
/* Face: the original look is drawn by the legacy code above, every    */
/* other style by face.c. WORRIED always goes through face.c.          */
/* ------------------------------------------------------------------ */
static void draw_face(FaceExpr ex, int heart_on) {
    if (face_style() != FACE_ORIGINAL || ex == EXPR_WORRIED) {
        face_draw(ex, heart_on);
        return;
    }
    switch (ex) {
    case EXPR_BLINK:     draw_eyes_closed(); draw_mouth_closed(); break;
    case EXPR_HAPPY:     draw_eyes_happy();  draw_mouth_closed(); break;
    case EXPR_LOVE:      draw_eyes_open(); draw_mouth_closed(); draw_shy();
                         if (heart_on) fill_heart(HEART_X, HEART_Y, HEART_S, RED);
                         break;
    case EXPR_TALK_OPEN: draw_eyes_open(); draw_mouth_open();   break;
    default:             draw_eyes_open(); draw_mouth_closed(); break;
    }
}

/* ------------------------------------------------------------------ */
/* Redraw helpers                                                      */
/* ------------------------------------------------------------------ */
static void redraw_idle(int eyes_open) {
    Paint_Clear(BLACK);
    draw_face(g_worried ? EXPR_WORRIED : (eyes_open ? EXPR_IDLE : EXPR_BLINK), 0);
    LCD_1IN3_Display(g_img);
}

static void redraw_talk(int open, int scroll_off) {
    Paint_Clear(BLACK);
    draw_face(open ? EXPR_TALK_OPEN : EXPR_IDLE, 0);

    draw_speech_bubble();

    /* Text: black on white, clipped to bubble interior */
    int text_x1 = BUBBLE_X1 + BUBBLE_R + 4;
    int text_x2 = BUBBLE_X2 - BUBBLE_R - 4;
    int ty = BUBBLE_Y1 + ((BUBBLE_Y2 - BUBBLE_Y1) - Font16.Height) / 2;
    int tx = text_x1 - scroll_off;
    const char *ptr = g_talk_text;
    /* Skip chars scrolled off the left */
    while (tx < text_x1 && *ptr) { tx += Font16.Width; ptr++; }
    if (*ptr && tx < text_x2) {
        /* Limit to chars that fit before the right edge */
        int vis = (text_x2 - tx) / (int)Font16.Width + 1;
        int slen = (int)strlen(ptr);
        if (vis > slen) vis = slen;
        char buf[64];
        if (vis > 63) vis = 63;
        memcpy(buf, ptr, (size_t)vis);
        buf[vis] = '\0';
        Paint_DrawString_EN((UWORD)tx, (UWORD)ty, buf, &Font16, BLACK, WHITE);
    }

    LCD_1IN3_Display(g_img);
}

static void redraw_love(int heart_on) {
    Paint_Clear(BLACK);
    draw_face(EXPR_LOVE, heart_on);
    LCD_1IN3_Display(g_img);
}

static void redraw_happy(int scroll_off) {
    Paint_Clear(BLACK);
    draw_face(EXPR_HAPPY, 0);

    draw_speech_bubble();

    int text_x1 = BUBBLE_X1 + BUBBLE_R + 4;
    int text_x2 = BUBBLE_X2 - BUBBLE_R - 4;
    int ty  = BUBBLE_Y1 + ((BUBBLE_Y2 - BUBBLE_Y1) - Font16.Height) / 2;
    int tx  = text_x1 - scroll_off;
    const char *ptr = g_happy_text;
    while (tx < text_x1 && *ptr) { tx += Font16.Width; ptr++; }
    if (*ptr && tx < text_x2) {
        int vis = (text_x2 - tx) / (int)Font16.Width + 1;
        int slen = (int)strlen(ptr);
        if (vis > slen) vis = slen;
        char buf[64];
        if (vis > 63) vis = 63;
        memcpy(buf, ptr, (size_t)vis);
        buf[vis] = '\0';
        Paint_DrawString_EN((UWORD)tx, (UWORD)ty, buf, &Font16, BLACK, WHITE);
    }

    LCD_1IN3_Display(g_img);
}

/* ------------------------------------------------------------------ */
/* Serial command parser (non-blocking, called every loop iteration)  */
/* Protocol: "<CMD> [arg]\n"                                          */
/*   TALK <text>   – talk animation with custom text                  */
/*   LOVE          – shy/love animation                               */
/*   HAPPY <text>  – happy animation with scrolling text              */
/*   IDLE          – return to idle                                   */
/*   MODE EYES|MONITOR – switch display mode                          */
/*   PAGE <n>      – select monitor page                              */
/*   THEME MINIMAL|GAUGE – select monitor theme                         */
/*   FACE ORIGINAL|ROUND|OVAL|CAT|BUDDY – select the eyes-mode look          */
/*   WORRY 0|1     – show / clear the worried face (server alert)       */
/*   STATS <cpu%> <mem%> <disk%> <tempC> <fanRPM> <uptime_s>          */
/*                 – server metrics (-1 = not available)              */
/*   WIFICFG\t<ssid>\t<pass>\t<host>\t<port>\t<token>  – save WiFi settings */
/*   WIFICLEAR     – erase WiFi settings;  WIFI STATUS – print state    */
/*   WIFI SCAN     – list 2.4 GHz networks (SCAN ... lines, SCAN END)   */
/*   SCREEN        – send a screenshot (SHOT ... lines, see shot.h)       */
/* The same lines are accepted over USB serial and the WiFi link.     */
/* ------------------------------------------------------------------ */
static bool g_line_from_net = false;     /* link the current line came from */
static enum { SHOT_NO, SHOT_USB, SHOT_NET } g_shot_req = SHOT_NO;

static bool shot_line_usb(const char *line) { printf("%s\n", line); return stdio_usb_connected(); }
static bool shot_line_net(const char *line) { return net_send_wait(line, 2000); }

static void handle_line(char *buf) {
    if (strncmp(buf, "TALK ", 5) == 0) {
        push_cmd(CMD_TALK, buf + 5);
    } else if (strcmp(buf, "LOVE") == 0) {
        push_cmd(CMD_LOVE, "");
    } else if (strncmp(buf, "HAPPY ", 6) == 0) {
        push_cmd(CMD_HAPPY, buf + 6);
    } else if (strcmp(buf, "IDLE") == 0) {
        push_cmd(CMD_IDLE, "");
    } else if (strcmp(buf, "MODE EYES") == 0) {
        push_cmd(CMD_MODE_EYES, "");
    } else if (strcmp(buf, "MODE MONITOR") == 0) {
        push_cmd(CMD_MODE_MONITOR, "");
    } else if (strncmp(buf, "PAGE ", 5) == 0) {
        push_cmd(CMD_PAGE, buf + 5);
    } else if (strncmp(buf, "THEME ", 6) == 0) {
        push_cmd(CMD_THEME, buf + 6);
    } else if (strncmp(buf, "FACE ", 5) == 0) {
        push_cmd(CMD_FACE, buf + 5);
    } else if (strncmp(buf, "WORRY ", 6) == 0) {
        push_cmd(CMD_WORRY, buf + 6);
    } else if (strncmp(buf, "STATS ", 6) == 0) {
        MonStats st;
        unsigned up = 0;
        if (sscanf(buf + 6, "%d %d %d %d %d %u",
                   &st.cpu, &st.mem, &st.disk, &st.temp, &st.fan, &up) >= 5) {
            st.uptime = up;
            monitor_push(&st);
            g_last_stats_ms = to_ms_since_boot(get_absolute_time());
            g_stats_dirty = 1;
        }
    } else if (strncmp(buf, "WIFICFG\t", 8) == 0) {
        /* WIFICFG <ssid> <pass> <host> <port> <token>, tab separated; the
         * password may be empty. Never echoed back. */
        char *f[5];
        int n = 0;
        f[n++] = buf + 8;
        for (char *q = buf + 8; *q && n < 5; q++) {
            if (*q == '\t') { *q = '\0'; f[n++] = q + 1; }
        }
        if (n == 5 && net_configure(f[0], f[1], f[2], atoi(f[3]), f[4]))
            printf("NET config accepted\n");
        else
            printf("NET config invalid\n");
    } else if (strcmp(buf, "WIFICLEAR") == 0) {
        net_clear_config();
    } else if (strcmp(buf, "WIFI STATUS") == 0) {
        printf("NET %s\n", net_state_name());
    } else if (strcmp(buf, "SCREEN") == 0) {
        g_shot_req = g_line_from_net ? SHOT_NET : SHOT_USB;   /* sent from the main loop */
    } else if (strcmp(buf, "WIFI SCAN") == 0) {
        net_scan();
    }
}

static void handle_net_line(char *buf) {
    g_line_from_net = true;
    handle_line(buf);
    g_line_from_net = false;
}

static void poll_serial(void) {
    static char buf[514];
    static int  len = 0;

    int c;
    while ((c = getchar_timeout_us(0)) != PICO_ERROR_TIMEOUT) {
        if (c == '\n' || c == '\r') {
            if (len == 0) continue;
            buf[len] = '\0';
            len = 0;
            handle_line(buf);
        } else if (len < (int)(sizeof(buf) - 2)) {
            buf[len++] = (char)c;
        }
    }
}

/* ------------------------------------------------------------------ */
/* app_run                                                             */
/* ------------------------------------------------------------------ */
void app_run(void) {
    DEV_Module_Init();
    DEV_SET_PWM(50);
    LCD_1IN3_Init(HORIZONTAL);
    LCD_1IN3_Clear(BLACK);

    g_img = (UWORD *)malloc(LCD_1IN3_WIDTH * LCD_1IN3_HEIGHT * 2);
    if (!g_img) return;

    Paint_NewImage((UBYTE *)g_img, LCD_1IN3_WIDTH, LCD_1IN3_HEIGHT, ROTATE_0, BLACK);
    Paint_SetScale(65);
    Paint_Clear(BLACK);

    DEV_KEY_Config(BTN_A);
    DEV_KEY_Config(BTN_B);
    DEV_KEY_Config(BTN_X);
    DEV_KEY_Config(BTN_Y);
    DEV_KEY_Config(JOY_LEFT);
    DEV_KEY_Config(JOY_RIGHT);

    draw_face(EXPR_IDLE, 0);
    LCD_1IN3_Display(g_img);
    printf("READY\n");
    net_init(handle_net_line);

    DisplayMode mode     = MODE_EYES;
    int mon_page         = 0;
    int mon_stale        = 0;
    int mon_redraw       = 0;

    AppState state       = STATE_IDLE;
    int idle_ms          = 0;
    int blinking         = 0;
    int blink_ms         = 0;
    int talk_phase_ms    = 0;
    int talk_open        = 0;
    int talk_count       = 0;
    int scroll_off       = 0;
    int love_phase_ms    = 0;
    int love_hearts_on   = 1;
    int love_blink_count = 0;
    int happy_ms         = 0;
    int happy_scroll_off = 0;

    /* Previous button levels for edge detection (1 = released) */
    int prev_a = 1, prev_b = 1, prev_x = 1, prev_y = 1, prev_l = 1, prev_r = 1;

    while (1) {
        /* ---- Button edges (press = falling edge) ---- */
        int lv_a = DEV_Digital_Read(BTN_A),     lv_b = DEV_Digital_Read(BTN_B);
        int lv_x = DEV_Digital_Read(BTN_X),     lv_y = DEV_Digital_Read(BTN_Y);
        int lv_l = DEV_Digital_Read(JOY_LEFT),  lv_r = DEV_Digital_Read(JOY_RIGHT);
        int ev_a = prev_a && !lv_a, ev_b = prev_b && !lv_b;
        int ev_x = prev_x && !lv_x, ev_y = prev_y && !lv_y;
        int ev_l = prev_l && !lv_l, ev_r = prev_r && !lv_r;
        prev_a = lv_a; prev_b = lv_b; prev_x = lv_x; prev_y = lv_y;
        prev_l = lv_l; prev_r = lv_r;

        /* ---- Mode toggle (A) ---- */
        if (ev_a) {
            if (mode == MODE_EYES) {
                mode = MODE_MONITOR;
                mon_redraw = 1;
            } else {
                mode = MODE_EYES;
                state = STATE_IDLE;
                blinking = idle_ms = 0;
                redraw_idle(1);
            }
            ev_b = ev_x = ev_y = 0;
        }

        if (mode == MODE_MONITOR) {

            if (ev_r) { mon_page = (mon_page + 1) % MONITOR_PAGES; mon_redraw = 1; }
            if (ev_l) { mon_page = (mon_page + MONITOR_PAGES - 1) % MONITOR_PAGES; mon_redraw = 1; }
            if (ev_b) { monitor_theme_next(); mon_redraw = 1; }

            int stale = monitor_has_data() &&
                        (to_ms_since_boot(get_absolute_time()) - g_last_stats_ms) > STATS_STALE_MS;
            if (stale != mon_stale) { mon_stale = stale; mon_redraw = 1; }

            if (g_stats_dirty) { g_stats_dirty = 0; mon_redraw = 1; }

            if (mon_redraw) {
                mon_redraw = 0;
                monitor_draw(mon_page, mon_stale);
                LCD_1IN3_Display(g_img);
            }

        } else if (state == STATE_IDLE) {

            if (ev_y) {
                state = STATE_TALKING;
                talk_phase_ms = 0; talk_open = 1; talk_count = 0;
                scroll_off = 0;
                blinking = idle_ms = 0;
                redraw_talk(1, 0);

            } else if (ev_b) {
                state = STATE_LOVE;
                love_phase_ms = 0; love_hearts_on = 1; love_blink_count = 0;
                blinking = idle_ms = 0;
                redraw_love(1);

            } else if (ev_x) {
                state = STATE_HAPPY;
                happy_ms = 0; happy_scroll_off = 0;
                blinking = idle_ms = 0;
                redraw_happy(0);

            } else if (!blinking) {
                idle_ms += LOOP_DELAY_MS;
                if (idle_ms >= BLINK_INTERVAL_MS) {
                    redraw_idle(0);
                    blinking = 1; blink_ms = 0; idle_ms = 0;
                } else if (face_style() == FACE_BUDDY &&
                           idle_ms / BUDDY_STEP_MS != (idle_ms - LOOP_DELAY_MS) / BUDDY_STEP_MS) {
                    buddy_step();
                    redraw_idle(1);
                }
            } else {
                blink_ms += LOOP_DELAY_MS;
                if (blink_ms >= BLINK_CLOSE_MS) {
                    redraw_idle(1);
                    blinking = 0;
                }
            }

        } else if (state == STATE_TALKING) {

            talk_phase_ms += LOOP_DELAY_MS;
            if (talk_phase_ms >= TALK_PHASE_MS) {
                talk_phase_ms = 0; talk_open = !talk_open; talk_count++;
                /* Advance scroll if text is wider than bubble */
                int vis_w  = BUBBLE_X2 - BUBBLE_X1 - 10;
                int text_w = (int)strlen(g_talk_text) * (int)Font16.Width;
                if (text_w > vis_w) {
                    scroll_off += SCROLL_PX;
                    if (scroll_off > text_w) scroll_off = 0;
                }
                if (talk_count >= TALK_CYCLES * 2) {
                    state = STATE_IDLE;
                    scroll_off = 0;
                    redraw_idle(1);
                } else {
                    redraw_talk(talk_open, scroll_off);
                }
            }

        } else if (state == STATE_LOVE) {

            love_phase_ms += LOOP_DELAY_MS;
            if (love_phase_ms >= LOVE_BLINK_MS) {
                love_phase_ms = 0;
                love_hearts_on = !love_hearts_on;
                love_blink_count++;
                if (love_blink_count >= LOVE_BLINKS * 2) {
                    state = STATE_IDLE;
                    redraw_idle(1);
                } else {
                    redraw_love(love_hearts_on);
                }
            }

        } else { /* STATE_HAPPY */

            int h_text_w = (int)strlen(g_happy_text) * (int)Font16.Width;
            int h_vis_w  = BUBBLE_X2 - BUBBLE_X1 - 10;
            if (h_text_w > h_vis_w) {
                happy_scroll_off += 2;
                if (happy_scroll_off >= h_text_w) {
                    state = STATE_IDLE;
                    happy_scroll_off = 0;
                    redraw_idle(1);
                } else {
                    redraw_happy(happy_scroll_off);
                }
            } else {
                /* Short text fits in bubble — show briefly then idle */
                happy_ms += LOOP_DELAY_MS;
                if (happy_ms >= HAPPY_DURATION_MS) {
                    state = STATE_IDLE;
                    happy_scroll_off = 0;
                    redraw_idle(1);
                } else {
                    redraw_happy(happy_scroll_off);
                }
            }
        }

        /* Process any pending serial command */
        poll_serial();
        net_poll();
        if (g_shot_req != SHOT_NO) {
            shot_line_fn out = g_shot_req == SHOT_NET ? shot_line_net : shot_line_usb;
            g_shot_req = SHOT_NO;
            shot_send(g_img, LCD_1IN3_WIDTH, LCD_1IN3_HEIGHT, out);
        }
        PendingCmd cmd;
        while ((cmd = pop_cmd()) != CMD_NONE) {

            if (cmd == CMD_MODE_MONITOR) {
                mode = MODE_MONITOR;
                mon_redraw = 1;
            } else if (cmd == CMD_PAGE) {
                int n = atoi(g_pending_arg);
                if (n >= 0 && n < MONITOR_PAGES) { mon_page = n; mon_redraw = 1; }
            } else if (cmd == CMD_THEME) {
                if (strcasecmp(g_pending_arg, "MINIMAL") == 0)    { monitor_set_theme(0); mon_redraw = 1; }
                else if (strcasecmp(g_pending_arg, "GAUGE") == 0) { monitor_set_theme(1); mon_redraw = 1; }
            } else if (cmd == CMD_FACE || cmd == CMD_WORRY) {
                if (cmd == CMD_FACE) {
                    int st = face_style_from_name(g_pending_arg);
                    if (st >= 0) face_set_style(st);
                } else {
                    g_worried = atoi(g_pending_arg) != 0;
                }
                if (mode == MODE_EYES && state == STATE_IDLE) { blinking = idle_ms = 0; redraw_idle(1); }
            } else if (cmd == CMD_MODE_EYES) {
                mode = MODE_EYES;
                state = STATE_IDLE;
                blinking = idle_ms = 0;
                redraw_idle(1);
            } else if (mode == MODE_MONITOR) {
                /* Face animations are ignored while the monitor is shown. */
            } else if (cmd == CMD_TALK) {
                strncpy(g_talk_text, g_pending_arg, sizeof(g_talk_text) - 1);
                state = STATE_TALKING;
                talk_phase_ms = 0; talk_open = 1; talk_count = 0; scroll_off = 0;
                blinking = idle_ms = 0;
                redraw_talk(1, 0);
            } else if (cmd == CMD_LOVE) {
                state = STATE_LOVE;
                love_phase_ms = 0; love_hearts_on = 1; love_blink_count = 0;
                blinking = idle_ms = 0;
                redraw_love(1);
            } else if (cmd == CMD_HAPPY) {
                strncpy(g_happy_text, g_pending_arg, sizeof(g_happy_text) - 1);
                state = STATE_HAPPY;
                happy_ms = 0; happy_scroll_off = 0;
                blinking = idle_ms = 0;
                redraw_happy(0);
            } else if (cmd == CMD_IDLE) {
                state = STATE_IDLE;
                blinking = idle_ms = 0;
                redraw_idle(1);
            }
        }

        DEV_Delay_ms(LOOP_DELAY_MS);
    }

    free(g_img);
}
