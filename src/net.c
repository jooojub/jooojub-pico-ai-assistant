#include "net.h"
#include "pico/stdlib.h"
#include "pico/cyw43_arch.h"
#include "pico/flash.h"
#include "hardware/flash.h"
#include "lwip/tcp.h"
#include "lwip/dns.h"
#include "lwip/netif.h"
#include <stdio.h>
#include <string.h>
#include <stddef.h>

#define CFG_MAGIC        0x50433031u
#define CFG_FLASH_OFFSET (PICO_FLASH_SIZE_BYTES - FLASH_SECTOR_SIZE)

#define JOIN_TIMEOUT_MS      30000
#define DNS_TIMEOUT_MS       10000
#define CONNECT_TIMEOUT_MS   10000
#define AUTH_TIMEOUT_MS       5000
#define RX_WATCHDOG_MS       30000   /* the agent pushes every few seconds */
#define RETRY_MS              3000
#define RETRY_AUTH_FAIL_MS   30000
#define SCAN_TIMEOUT_MS      12000
#define SCAN_MAX             24

typedef struct {
    uint32_t magic;
    uint16_t port;
    uint16_t reserved;
    char     ssid[33];
    char     pass[64];
    char     host[64];
    char     token[64];
    uint32_t crc;
} NetCfg;

typedef enum {
    ST_OFF, ST_JOIN, ST_JOINING, ST_RESOLVE, ST_RESOLVING,
    ST_CONNECT, ST_CONNECTING, ST_AUTH, ST_ONLINE, ST_BACKOFF
} NetState;

static const char *const STATE_NAMES[] = {
    "off", "join", "joining", "resolve", "resolving",
    "connect", "connecting", "auth", "online", "backoff"
};

static net_line_cb      g_on_line;
static NetCfg           g_cfg;
static bool             g_have_cfg   = false;
static bool             g_cyw_ready  = false;
static NetState         g_state      = ST_OFF;
static uint32_t         g_state_ms   = 0;     /* when the state was entered */
static uint32_t         g_retry_at   = 0;
static uint32_t         g_last_rx_ms = 0;
static struct tcp_pcb  *g_pcb        = NULL;
static ip_addr_t        g_addr;
static volatile int     g_dns_result = 0;     /* 0 pending, 1 ok, -1 failed */
static volatile bool    g_kill       = false; /* callback asked for teardown */
static int              g_kill_delay = RETRY_MS;
static char             g_line[512];
static int              g_line_len   = 0;

/* settings queued by net_configure()/net_clear_config() */
static NetCfg           g_new_cfg;
static volatile int     g_cfg_op     = 0;     /* 0 none, 1 save, 2 clear */

/* network scan */
typedef enum { SCAN_NONE, SCAN_REQUESTED, SCAN_RUNNING, SCAN_REPORTING } ScanPhase;
typedef struct { char ssid[33]; int16_t rssi; bool secured; } ScanEntry;
static ScanPhase        g_scan       = SCAN_NONE;
static ScanEntry        g_found[SCAN_MAX];
static int              g_found_n    = 0;
static int              g_report_i   = 0;
static uint32_t         g_scan_ms    = 0;

static uint32_t now_ms(void) { return to_ms_since_boot(get_absolute_time()); }

/* ------------------------------------------------------------------ */
/* Settings in flash                                                   */
/* ------------------------------------------------------------------ */
static uint32_t crc32(const void *data, size_t n) {
    const uint8_t *p = data;
    uint32_t c = 0xFFFFFFFFu;
    while (n--) {
        c ^= *p++;
        for (int i = 0; i < 8; i++) c = (c >> 1) ^ (0xEDB88320u & (uint32_t)-(int32_t)(c & 1));
    }
    return ~c;
}

static bool cfg_valid(const NetCfg *c) {
    return c->magic == CFG_MAGIC &&
           c->crc == crc32(c, offsetof(NetCfg, crc)) &&
           c->ssid[0] && c->host[0] && c->token[0] && c->port > 0;
}

static void flash_job(void *param) {
    flash_range_erase(CFG_FLASH_OFFSET, FLASH_SECTOR_SIZE);
    if (param) flash_range_program(CFG_FLASH_OFFSET, (const uint8_t *)param, FLASH_PAGE_SIZE);
}

static bool flash_store(const NetCfg *c) {
    static uint8_t page[FLASH_PAGE_SIZE];
    memset(page, 0xFF, sizeof(page));
    if (c) memcpy(page, c, sizeof(NetCfg));
    return flash_safe_execute(flash_job, c ? page : NULL, 2000) == PICO_OK;
}

/* ------------------------------------------------------------------ */
/* State handling                                                      */
/* ------------------------------------------------------------------ */
static void set_state(NetState s) {
    if (s == g_state) return;
    g_state = s;
    g_state_ms = now_ms();
    if (s == ST_ONLINE) {
        printf("NET online %s\n", ip4addr_ntoa(netif_ip4_addr(netif_default)));
    } else {
        printf("NET %s\n", STATE_NAMES[s]);
    }
}

static void teardown(void) {
    if (g_pcb) {
        tcp_arg(g_pcb, NULL);
        tcp_recv(g_pcb, NULL);
        tcp_err(g_pcb, NULL);
        if (tcp_close(g_pcb) != ERR_OK) tcp_abort(g_pcb);
        g_pcb = NULL;
    }
    g_line_len = 0;
    g_kill = false;
}

static void backoff(int ms) {
    teardown();
    g_retry_at = now_ms() + (uint32_t)ms;
    set_state(ST_BACKOFF);
}

static bool link_up(void) {
    return cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA) == CYW43_LINK_UP;
}

/* ------------------------------------------------------------------ */
/* lwIP callbacks (run inside cyw43_arch_poll — only set flags/state)  */
/* ------------------------------------------------------------------ */
static void handle_rx_line(char *line) {
    if (g_state == ST_AUTH) {
        if (strcmp(line, "OK") == 0) {
            set_state(ST_ONLINE);
            net_send_line("READY");
        } else {
            printf("NET auth rejected\n");
            g_kill = true;
            g_kill_delay = RETRY_AUTH_FAIL_MS;
        }
    } else if (g_state == ST_ONLINE && g_on_line) {
        g_on_line(line);
    }
}

static err_t on_recv(void *arg, struct tcp_pcb *pcb, struct pbuf *p, err_t err) {
    (void)arg; (void)err;
    if (!p) {                                   /* server closed the connection */
        g_kill = true;
        g_kill_delay = RETRY_MS;
        return ERR_OK;
    }
    g_last_rx_ms = now_ms();
    for (struct pbuf *q = p; q; q = q->next) {
        const char *d = q->payload;
        for (u16_t i = 0; i < q->len; i++) {
            char ch = d[i];
            if (ch == '\n' || ch == '\r') {
                if (g_line_len > 0) {
                    g_line[g_line_len] = '\0';
                    g_line_len = 0;
                    handle_rx_line(g_line);
                }
            } else if (g_line_len < (int)sizeof(g_line) - 1) {
                g_line[g_line_len++] = ch;
            } else {
                g_line_len = 0;                 /* overlong line: drop it */
            }
        }
    }
    tcp_recved(pcb, p->tot_len);
    pbuf_free(p);
    return ERR_OK;
}

static void on_err(void *arg, err_t err) {
    (void)arg; (void)err;
    g_pcb = NULL;                               /* lwIP already freed it */
    g_kill = true;
    g_kill_delay = RETRY_MS;
}

static err_t on_connected(void *arg, struct tcp_pcb *pcb, err_t err) {
    (void)arg;
    if (err != ERR_OK) { g_kill = true; g_kill_delay = RETRY_MS; return err; }
    char msg[80];
    int n = snprintf(msg, sizeof(msg), "AUTH %s\n", g_cfg.token);
    if (tcp_write(pcb, msg, (u16_t)n, TCP_WRITE_FLAG_COPY) != ERR_OK || tcp_output(pcb) != ERR_OK) {
        g_kill = true; g_kill_delay = RETRY_MS;
        return ERR_OK;
    }
    g_last_rx_ms = now_ms();
    set_state(ST_AUTH);
    return ERR_OK;
}

static void on_dns(const char *name, const ip_addr_t *addr, void *arg) {
    (void)name; (void)arg;
    if (addr) { g_addr = *addr; g_dns_result = 1; }
    else      { g_dns_result = -1; }
}

/* ------------------------------------------------------------------ */
/* Public API                                                          */
/* ------------------------------------------------------------------ */
bool net_is_online(void)         { return g_state == ST_ONLINE; }
const char *net_state_name(void) { return STATE_NAMES[g_state]; }

bool net_send_line(const char *line) {
    if (!g_pcb || (g_state != ST_ONLINE && g_state != ST_AUTH)) return false;
    char msg[96];
    int n = snprintf(msg, sizeof(msg), "%s\n", line);
    if (tcp_write(g_pcb, msg, (u16_t)n, TCP_WRITE_FLAG_COPY) != ERR_OK) return false;
    return tcp_output(g_pcb) == ERR_OK;
}

bool net_send_wait(const char *line, int timeout_ms) {
    static char msg[512];
    int n = snprintf(msg, sizeof(msg), "%s\n", line);
    if (n >= (int)sizeof(msg)) return false;
    uint32_t start = now_ms();
    while (g_pcb && g_state == ST_ONLINE && !g_kill) {
        if (tcp_sndbuf(g_pcb) >= n && tcp_write(g_pcb, msg, (u16_t)n, TCP_WRITE_FLAG_COPY) == ERR_OK)
            return tcp_output(g_pcb) == ERR_OK;
        if (now_ms() - start > (uint32_t)timeout_ms) return false;
        tcp_output(g_pcb);
        cyw43_arch_poll();                      /* takes in ACKs, frees buffers */
        sleep_ms(1);
    }
    return false;
}

static bool fits(const char *s, size_t cap) { return s && strlen(s) < cap; }

bool net_configure(const char *ssid, const char *pass, const char *host, int port, const char *token) {
    if (!fits(ssid, sizeof(g_new_cfg.ssid)) || !fits(pass, sizeof(g_new_cfg.pass)) ||
        !fits(host, sizeof(g_new_cfg.host)) || !fits(token, sizeof(g_new_cfg.token)) ||
        !ssid[0] || !host[0] || !token[0] || port < 1 || port > 65535)
        return false;
    memset(&g_new_cfg, 0, sizeof(g_new_cfg));
    g_new_cfg.magic = CFG_MAGIC;
    g_new_cfg.port  = (uint16_t)port;
    strcpy(g_new_cfg.ssid, ssid);
    strcpy(g_new_cfg.pass, pass);
    strcpy(g_new_cfg.host, host);
    strcpy(g_new_cfg.token, token);
    g_new_cfg.crc = crc32(&g_new_cfg, offsetof(NetCfg, crc));
    g_cfg_op = 1;
    return true;
}

void net_clear_config(void) { g_cfg_op = 2; }

static bool cyw_start(void) {
    if (g_cyw_ready) return true;
    if (cyw43_arch_init() != 0) { printf("NET radio init failed\n"); return false; }
    cyw43_arch_enable_sta_mode();
    g_cyw_ready = true;
    return true;
}

static void apply_cfg_op(void) {
    int op = g_cfg_op;
    if (!op) return;
    g_cfg_op = 0;
    teardown();
    if (g_cyw_ready) cyw43_wifi_leave(&cyw43_state, CYW43_ITF_STA);

    if (op == 1) {
        g_cfg = g_new_cfg;
        memset(&g_new_cfg, 0, sizeof(g_new_cfg));
        if (flash_store(&g_cfg)) printf("NET config saved\n");
        else                     printf("NET config NOT saved (flash error)\n");
        g_have_cfg = true;
        if (cyw_start()) { g_state = ST_OFF; set_state(ST_JOIN); }
    } else {
        flash_store(NULL);
        memset(&g_cfg, 0, sizeof(g_cfg));
        g_have_cfg = false;
        g_state = ST_BACKOFF;                   /* force the message below */
        set_state(ST_OFF);
        printf("NET config cleared\n");
    }
}

/* ------------------------------------------------------------------ */
/* Network scan                                                        */
/* ------------------------------------------------------------------ */
void net_scan(void) { if (g_scan == SCAN_NONE) g_scan = SCAN_REQUESTED; }

/* Strongest entry per SSID; the weakest one makes room when the list is full. */
static int on_scan_result(void *env, const cyw43_ev_scan_result_t *r) {
    (void)env;
    if (!r || g_scan != SCAN_RUNNING || r->ssid_len == 0 || r->ssid_len > 32) return 0;
    for (int i = 0; i < r->ssid_len; i++)
        if (r->ssid[i] < 0x20 || r->ssid[i] == 0x7F) return 0;   /* would break the line protocol */

    int slot = -1, weakest = 0;
    for (int i = 0; i < g_found_n; i++) {
        if (strlen(g_found[i].ssid) == r->ssid_len && memcmp(g_found[i].ssid, r->ssid, r->ssid_len) == 0) {
            if (r->rssi <= g_found[i].rssi) return 0;
            slot = i;
            break;
        }
        if (g_found[i].rssi < g_found[weakest].rssi) weakest = i;
    }
    if (slot < 0) {
        if (g_found_n < SCAN_MAX)                     slot = g_found_n++;
        else if (r->rssi > g_found[weakest].rssi)     slot = weakest;
        else                                          return 0;
    }
    memcpy(g_found[slot].ssid, r->ssid, r->ssid_len);
    g_found[slot].ssid[r->ssid_len] = '\0';
    g_found[slot].rssi    = r->rssi;
    g_found[slot].secured = r->auth_mode != 0;
    return 0;
}

/* The request may have come over either link, so answer on both. */
static void scan_say(const char *line) {
    printf("%s\n", line);
    if (g_state == ST_ONLINE) net_send_line(line);
}

static void scan_poll(void) {
    char line[64];
    switch (g_scan) {
    case SCAN_REQUESTED: {
        if (!cyw_start()) { scan_say("SCAN FAIL"); g_scan = SCAN_NONE; break; }
        if (g_state == ST_JOINING) {            /* the radio cannot join and scan at once */
            cyw43_wifi_leave(&cyw43_state, CYW43_ITF_STA);
            backoff(0);                         /* rejoins as soon as the scan is over */
        }
        cyw43_wifi_scan_options_t opt = {0};
        g_found_n = g_report_i = 0;
        g_scan_ms = now_ms();
        g_scan = SCAN_RUNNING;
        if (cyw43_wifi_scan(&cyw43_state, &opt, NULL, on_scan_result) != 0) {
            scan_say("SCAN FAIL");
            g_scan = SCAN_NONE;
        }
        break;
    }
    case SCAN_RUNNING:
        if (!cyw43_wifi_scan_active(&cyw43_state) || now_ms() - g_scan_ms > SCAN_TIMEOUT_MS)
            g_scan = SCAN_REPORTING;
        break;
    case SCAN_REPORTING:                        /* one line per loop: keeps the TCP queue short */
        if (g_report_i < g_found_n) {
            const ScanEntry *e = &g_found[g_report_i++];
            snprintf(line, sizeof(line), "SCAN %d %d %s", e->rssi, e->secured, e->ssid);
        } else {
            snprintf(line, sizeof(line), "SCAN END %d", g_found_n);
            g_scan = SCAN_NONE;
        }
        scan_say(line);
        break;
    default:
        break;
    }
}

void net_init(net_line_cb on_line) {
    g_on_line = on_line;
    const NetCfg *stored = (const NetCfg *)(XIP_BASE + CFG_FLASH_OFFSET);
    if (cfg_valid(stored)) {
        g_cfg = *stored;
        g_have_cfg = true;
        if (cyw_start()) set_state(ST_JOIN);
    } else {
        printf("NET not configured\n");
    }
}

void net_poll(void) {
    apply_cfg_op();
    if (g_cyw_ready) cyw43_arch_poll();
    scan_poll();
    if (!g_cyw_ready || !g_have_cfg) return;

    uint32_t now = now_ms();

    if (g_kill) {
        printf("NET connection lost\n");
        backoff(g_kill_delay);
    }
    if (g_state >= ST_RESOLVE && g_state != ST_BACKOFF && !link_up()) {
        printf("NET wifi link lost\n");
        teardown();
        set_state(ST_JOIN);
    }

    switch (g_state) {
    case ST_JOIN: {
        if (g_scan != SCAN_NONE) break;         /* wait for the scan to finish */
        uint32_t auth = g_cfg.pass[0] ? CYW43_AUTH_WPA2_MIXED_PSK : CYW43_AUTH_OPEN;
        if (cyw43_arch_wifi_connect_async(g_cfg.ssid, g_cfg.pass[0] ? g_cfg.pass : NULL, auth) == 0)
            set_state(ST_JOINING);
        else
            backoff(RETRY_MS);
        break;
    }
    case ST_JOINING: {
        int ls = cyw43_tcpip_link_status(&cyw43_state, CYW43_ITF_STA);
        if (ls == CYW43_LINK_UP) {
            set_state(ST_RESOLVE);
        } else if (ls < 0 || now - g_state_ms > JOIN_TIMEOUT_MS) {
            printf("NET join failed (%d)\n", ls);
            backoff(RETRY_MS * 2);
        }
        break;
    }
    case ST_RESOLVE: {
        g_dns_result = 0;
        err_t e = dns_gethostbyname(g_cfg.host, &g_addr, on_dns, NULL);
        if (e == ERR_OK)              set_state(ST_CONNECT);
        else if (e == ERR_INPROGRESS) set_state(ST_RESOLVING);
        else                          { printf("NET dns error\n"); backoff(RETRY_MS); }
        break;
    }
    case ST_RESOLVING:
        if (g_dns_result == 1)       set_state(ST_CONNECT);
        else if (g_dns_result < 0 || now - g_state_ms > DNS_TIMEOUT_MS) {
            printf("NET dns failed\n");
            backoff(RETRY_MS);
        }
        break;
    case ST_CONNECT:
        g_pcb = tcp_new_ip_type(IPADDR_TYPE_V4);
        if (!g_pcb) { backoff(RETRY_MS); break; }
        tcp_recv(g_pcb, on_recv);
        tcp_err(g_pcb, on_err);
        g_line_len = 0;
        if (tcp_connect(g_pcb, &g_addr, g_cfg.port, on_connected) != ERR_OK) { backoff(RETRY_MS); break; }
        set_state(ST_CONNECTING);
        break;
    case ST_CONNECTING:
        if (now - g_state_ms > CONNECT_TIMEOUT_MS) { printf("NET connect timeout\n"); backoff(RETRY_MS); }
        break;
    case ST_AUTH:
        if (now - g_state_ms > AUTH_TIMEOUT_MS) { printf("NET auth timeout\n"); backoff(RETRY_MS); }
        break;
    case ST_ONLINE:
        if (now - g_last_rx_ms > RX_WATCHDOG_MS) { printf("NET server silent\n"); backoff(RETRY_MS); }
        break;
    case ST_BACKOFF:
        if ((int32_t)(now - g_retry_at) >= 0)
            set_state(link_up() ? ST_RESOLVE : ST_JOIN);
        break;
    default:
        break;
    }
}
