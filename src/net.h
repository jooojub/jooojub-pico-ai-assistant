#ifndef _NET_H_
#define _NET_H_

#include <stdbool.h>

/*
 * WiFi link to the server agent (Pico W / WH).
 *
 * Settings (SSID, password, server host/port, token) live in the last flash
 * sector. When they are present the Pico joins the network, connects to the
 * agent over TCP, authenticates with `AUTH <token>` and then exchanges the
 * same text lines as the USB serial link.
 *
 * Everything runs from net_poll() in the main loop (lwIP poll mode).
 */

typedef void (*net_line_cb)(char *line);   /* line is mutable, no trailing \n */

void        net_init(net_line_cb on_line);
void        net_poll(void);

/* Queue new settings; they are saved and applied on the next net_poll().
 * Returns false if the arguments are unusable. */
bool        net_configure(const char *ssid, const char *pass,
                          const char *host, int port, const char *token);
void        net_clear_config(void);

/* Queue a scan for 2.4 GHz networks (works without settings too). Results go
 * out as `SCAN <rssi> <secured 0|1> <ssid>` lines, then `SCAN END <n>`, or a
 * single `SCAN FAIL`. */
void        net_scan(void);

bool        net_send_line(const char *line);   /* only while online */
/* Like net_send_line() for long lines: polls the network until the line is
 * queued or `timeout_ms` passed. Main loop only, not from a line callback. */
bool        net_send_wait(const char *line, int timeout_ms);
bool        net_is_online(void);
const char *net_state_name(void);

#endif
