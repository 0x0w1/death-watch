/* SPDX-License-Identifier: GPL-3.0-or-later */
/* vox.c: Death Watch VOX terminal for the Galaxy Fit3 (SM-R390, firmware R390XXU0AZA3), as an .f3x app for yksen/fit3-toolkit.
 *
 * What it is, measured against the toolkit (docs/f3x.md, docs/details.md, docs/status.md of fit3-toolkit):
 *  - It runs as an app of the toolkit's Application Hub: full screen (256 x 402) while it is open. The hub decides when it opens and closes; the side key still goes to the
 *    stock watch face and nothing of ours runs at boot. A widget left on lv_layer_top() after destroy() would point into this app's code, which the hub frees: do not.
 *  - Typewriter: one character every CHAR_MS on an lv_timer, a block cursor '_' while typing.
 *  - Haptics: the firmware has no free-form vibration call that we know of, only motor_once(id) with 80 stock patterns; id 1 is a short 80 ms pulse, id 4 three pulses.
 *    So a keystroke buzzes at most every BUZZ_GAP_MS (an 80 ms pulse per 40 ms character would blur into one long buzz). The Fit3 has no speaker: no beeps.
 *  - Text: the watch-face fonts are Roboto, ASCII only, and a missing glyph may read an uninitialised pointer (ui.h, mk_text). Every string shown here is ASCII:
 *    text from notifications is filtered, each non-ASCII character becomes '?'. Korean text therefore shows as '?'.
 *  - Notifications: read from RAM with the firmware's notice lookup (details.md section 8, seen on a watch); new ones are typed as [APP] TITLE: TEXT.
 *  - [SCAN]: the heart-rate getter is not known yet (details.md section 9). The key reports that instead of inventing a value.
 *
 * Build:  python3 -I <fit3-toolkit>/src/f3x/build_f3x.py fit3/vox.c vox.f3x --icon fit3/icon.png      (scripts/build_fit3.sh does this)
 * Rules of the format: no globals (all state in app_malloc'd memory), no libc, no libgcc. */
#include "ui.h"

/* ---- firmware functions not in ui.h (addresses: fit3-toolkit docs/details.md section 8, R390XXU0AZA3 only) ---- */
#define fetch_notice(buf, group, index, count) F(0x2c0ed1f8, void, (void *, u32, u32, u32, void *))(buf, 1, group, index, count)
#define NOTICE_REC_SIZE 0x600                                              /* the record is 0x568 bytes; a larger buffer as kbd.c does */
#define NOTICE_SEQ 0x124
#define NOTICE_TITLE 0x1b8
#define NOTICE_TEXT 0x25a
#define NOTICE_APP 0x47c
#define NOTICE_GROUPS 32                                                   /* groups seen in use are small numbers; 0..63 were walked without harm */

#define FT_LOG ROBOTO_MEDIUM(10)                                           /* 20 px */
#define SAVE_PATH "/user/deathwatch.sav"
#define SAVE_MAGIC 0x31585644u                                             /* "DVX1" */

/* ---- tuning ---- */
#define LINES 9                                                            /* rows of the log */
#define COLS 19                                                            /* characters per row: Roboto Medium 20 px, capitals about 12 px, 236 px wide */
#define HIST 40                                                            /* committed lines kept for [LOG] */
#define QUEUE 24                                                           /* lines waiting to be typed */
#define SEEN 32                                                            /* notice seq ids already shown */
#define TICK_MS 40
#define CHAR_TICKS 1                                                       /* one character per tick: 40 ms */
#define BUZZ_GAP_MS 150
#define SCAN_MS 5000
#define LOG_Y 64
#define ROW_H 30
#define KEY_Y 340
#define SCANLINES 1                                                        /* 0 leaves out the CRT lines (about 65 small objects) */
#define SCANLINE_STEP 6

/* ---- faction presets (RGB565) ---- */
#define THEMES 3
static const char *const THEME_NAME[THEMES] = { "ADEPTUS MECHANICUS", "IMPERIAL GUARD", "INQUISITION" };
static const u16 THEME_FG[THEMES] = { 0x07e8, 0xfd80, 0xf945 };           /* #00FF41, #FFB000, #FF2A2A */
static const u16 THEME_DIM[THEMES] = { 0x0405, 0x82c0, 0x80a2 };          /* the same at half brightness */
static const u16 THEME_ACC[THEMES] = { 0xf945, 0xef5a, 0xfd80 };          /* inbound transmissions */

static const char *const BOOT[] = {
    "+++ COGITATOR BOOT +++",
    "RITE OF AWAKENING..OK",
    "MACHINE SPIRIT...CALM",
    "VOX RELAY......ONLINE",
    "NOOSPHERE LINK ESTABLISHED...",
    "AWAITING ORDERS.",
};
#define BOOT_N (sizeof BOOT / sizeof BOOT[0])

typedef struct { char t[COLS + 1]; u8 accent, pad[3]; } Line;
typedef struct { u32 magic, theme; } SaveFile;

typedef struct {
    Line hist[HIST]; u32 hist_n;                                           /* ring of committed lines; hist_n counts all */
    Line queue[QUEUE]; u32 q_head, q_tail;                                 /* FIFO of lines to type */
    Line cur; u32 cur_len, cur_total; u8 typing, theme, dirty, scanned;
    u32 view_back;                                                         /* 0 = live, n = n rows scrolled back */
    u32 now, next_at, last_buzz, last_scan, dirty_t, rnd, glitch_until, glitch_next, blink_t;
    u32 seen[SEEN], seen_n;
    u8 *rec;
    char tmp[200];
    lv_obj_t *root, *hdr, *sub, *row[LINES], *key[3], *key_lab[3], *glitch, *deco[8];
#if SCANLINES
    lv_obj_t *scan[SCREEN_H / SCANLINE_STEP + 1];
#endif
    lv_timer_t *timer;
    char c_row[LINES][TXT_MAX], c_sub[TXT_MAX], c_key[3][TXT_MAX];
} Vox;

/* ---- small helpers (no libc) ---- */
static u32 slen(const char *s) { u32 n = 0; while (s[n]) n++; return n; }
static u32 rnd(Vox *s) { u32 x = s->rnd; x ^= x << 13; x ^= x >> 17; x ^= x << 5; return s->rnd = x ? x : 0x9e3779b9u; }
static u32 since(Vox *s, u32 t) { return s->now - t; }

/* UTF-8 -> printable upper-case ASCII; every non-ASCII character becomes one '?'. Stops at n - 1 bytes of output or at max input bytes. */
static char *ascii_upper(char *d, const u8 *src, u32 max, u32 n) {
    u32 i = 0, o = 0;
    while (i < max && src[i] && o + 1 < n) {
        u8 c = src[i];
        if (c < 0x80) { d[o++] = (char)(c < 32 ? ' ' : (c >= 'a' && c <= 'z') ? c - 32 : c); i++; }
        else { d[o++] = '?'; i++; while (i < max && (src[i] & 0xc0) == 0x80) i++; }
    }
    d[o] = 0; return d + o;
}

static void buzz(Vox *s, u32 id) { motor_once(id, 1); s->last_buzz = s->now; }           /* flag 1: follows the user's vibration setting */

/* ---- queue and history ---- */
static void push_line(Vox *s, const char *t, u32 n, u8 accent) {
    if (s->q_tail - s->q_head >= QUEUE) s->q_head++;                       /* full: drop the oldest waiting line */
    Line *l = &s->queue[s->q_tail++ % QUEUE];
    if (n > COLS) n = COLS;
    mcopy(l->t, t, n); l->t[n] = 0; l->accent = accent;
}

/* wraps text into rows of COLS characters at spaces; the first row starts with `first`, the others with two spaces */
static void enqueue(Vox *s, const char *first, const char *text, u8 accent) {
    char row[COLS + 1]; u32 p = 0, i = 0, n = slen(text);
    p = (u32)(put(row, first) - row);
    while (i < n) {
        while (i < n && text[i] == ' ' && p <= 2) i++;                     /* no leading blanks on a row */
        u32 room = COLS - p, take = n - i;
        if (take > room) {
            take = room;
            u32 k = take; while (k > 0 && text[i + k] != ' ') k--;        /* break at the last blank that fits */
            if (k > room / 2) take = k;
        }
        mcopy(row + p, text + i, take); p += take; i += take;
        push_line(s, row, p, accent);
        row[0] = ' '; row[1] = ' '; p = 2;
    }
    if (n == 0) push_line(s, row, p, accent);
}
static void say(Vox *s, const char *text) { enqueue(s, "> ", text, 0); }

static const Line *hist_at(Vox *s, u32 i) { return &s->hist[i % HIST]; }
static void commit(Vox *s) {
    Line *h = &s->hist[s->hist_n++ % HIST];
    mcopy(h, &s->cur, sizeof(Line));
    if (s->view_back) s->view_back++;                                      /* keep the archive page still while new lines arrive */
}

/* ---- notifications ---- */
static int seen_has(Vox *s, u32 seq) { for (u32 i = 0; i < SEEN && i < s->seen_n; i++) if (s->seen[i] == seq) return 1; return 0; }
static void seen_add(Vox *s, u32 seq) { s->seen[s->seen_n++ % SEEN] = seq; if (s->seen_n >= 2 * SEEN) s->seen_n -= SEEN; }

/* announce = 0 on the first scan: what is already there is remembered, not typed */
static u32 scan_notices(Vox *s, int announce) {
    u32 fresh = 0;
    if (!s->rec) return 0;
    for (u32 g = 0; g < NOTICE_GROUPS; g++) {
        u32 count = 0;
        fetch_notice(s->rec, g, 0, &count); count &= 0xff;               /* count is a byte */
        if (!count) continue;
        if (count > 1) { u32 c2 = 0; fetch_notice(s->rec, g, count - 1, &c2); }   /* the latest is at count - 1 */
        u32 seq = *(u32 *)(s->rec + NOTICE_SEQ);
        if (seen_has(s, seq)) continue;
        seen_add(s, seq); fresh++;
        if (!announce) continue;
        char *b = s->tmp;
        b = put(b, "["); b = ascii_upper(b, s->rec + NOTICE_APP, 0x82, 9); b = put(b, "] ");
        b = ascii_upper(b, s->rec + NOTICE_TITLE, 0xa2, 17); b = put(b, ": ");
        ascii_upper(b, s->rec + NOTICE_TEXT, 0x222, (u32)(s->tmp + sizeof s->tmp - b));
        enqueue(s, "", s->tmp, 1);
    }
    return fresh;
}

/* ---- drawing ---- */
static void render(Vox *s) {
    u32 t = s->theme; char b[TXT_MAX];
    int blink = (s->now / 500) & 1;
    u32 live_rows = s->view_back ? LINES : LINES - 1;                     /* live: the last row is the prompt */
    u32 end = s->hist_n > s->view_back ? s->hist_n - s->view_back : 0;
    for (u32 r = 0; r < LINES; r++) {
        lv_obj_t *lab = s->row[r];
        if (r < live_rows) {
            i32 idx = (i32)end - (i32)live_rows + (i32)r;
            if (idx < 0 || (u32)idx + HIST < s->hist_n) { set_txt(lab, s->c_row[r], ""); continue; }
            const Line *l = hist_at(s, (u32)idx);
            set_txt(lab, s->c_row[r], l->t);
            set_text_color(lab, l->accent ? THEME_ACC[t] : THEME_FG[t]);
        } else if (s->typing) {
            mcopy(b, s->cur.t, s->cur_len); put(b + s->cur_len, "_");
            set_txt(lab, s->c_row[r], b); set_text_color(lab, s->cur.accent ? THEME_ACC[t] : THEME_FG[t]);
        } else {
            set_txt(lab, s->c_row[r], blink ? "> _" : "> "); set_text_color(lab, THEME_FG[t]);
        }
    }
    if (s->view_back) { char *p = put(b, "ARCHIVE -"); putn(p, s->view_back, 1); }
    else put(b, THEME_NAME[t]);
    set_txt(s->sub, s->c_sub, b);
    set_txt(s->key_lab[0], s->c_key[0], s->view_back ? "[LIVE]" : "[LOG]");
}

static void apply_theme(Vox *s) {
    u32 t = s->theme;
    set_text_color(s->hdr, THEME_ACC[t]); set_text_color(s->sub, THEME_DIM[t]);
    for (int i = 0; i < 3; i++) set_text_color(s->key_lab[i], THEME_FG[t]);
    for (int i = 0; i < 8; i++) set_bg_color(s->deco[i], THEME_DIM[t]);
    set_bg_color(s->glitch, THEME_FG[t]);
    for (u32 r = 0; r < LINES; r++) s->c_row[r][0] = 1;                    /* force a redraw with the new colours */
}

static lv_obj_t *mk_deco(lv_obj_t *p, i32 x, i32 y, i32 w, i32 h, u16 c) {
    lv_obj_t *o = mk_box(p, x, y, w, h, 0, c);
    lv_obj_clear_flag(o, FL_CLICKABLE);                                    /* taps go through to what is below */
    return o;
}

/* ---- input ---- */
static void on_key(lv_event_t *e) {
    Vox *s = (Vox *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    lv_obj_t *k = lv_event_get_target(e);
    s->now = lv_tick_get();
    if (k == s->key[0]) {                                                  /* [LOG]: page back through the archive, then back to live */
        u32 avail = s->hist_n < HIST ? s->hist_n : HIST;
        u32 max_back = avail > LINES ? avail - LINES : 0;              /* the oldest page still fills the screen */
        u32 next = s->view_back + (LINES - 1);
        s->view_back = s->view_back < max_back ? (next < max_back ? next : max_back) : 0;
        buzz(s, 1);
    } else if (k == s->key[1]) {                                           /* [SCAN] */
        say(s, "BIO-SCAN INITIATED...");
        say(s, "AUSPEX: HR LINK NOT MAPPED");
    } else if (k == s->key[2]) {                                           /* [THEME] */
        s->theme = (u8)((s->theme + 1) % THEMES); s->dirty = 1; s->dirty_t = s->now;
        apply_theme(s);
        char *p = put(s->tmp, "THEME >> "); put(p, THEME_NAME[s->theme]);
        say(s, s->tmp);
    }
    render(s);
}

/* ---- the clock of the app ---- */
static void tick(lv_timer_t *tm) {
    Vox *s = (Vox *)timer_user_data(tm);
    s->now = lv_tick_get();

    if (!s->typing && s->q_head != s->q_tail && (i32)(s->now - s->next_at) >= 0) {
        mcopy(&s->cur, &s->queue[s->q_head++ % QUEUE], sizeof(Line));
        s->cur_len = 0; s->cur_total = slen(s->cur.t); s->typing = 1;
        if (s->cur.accent && s->cur.t[0] == '[') { buzz(s, 4); s->next_at = s->now + 450; }   /* an inbound transmission: three pulses, then type */
    }
    if (s->typing && (i32)(s->now - s->next_at) >= 0) {
        if (s->cur_len < s->cur_total) {
            char c = s->cur.t[s->cur_len++];
            if (c != ' ' && c != '.' && since(s, s->last_buzz) >= BUZZ_GAP_MS) buzz(s, 1);
            s->next_at = s->now + (c == '.' ? TICK_MS / 2 : c == ':' || c == '>' ? TICK_MS * 3 : TICK_MS * CHAR_TICKS);
        } else {
            commit(s); s->typing = 0; s->next_at = s->now + 120;
        }
    }

    if (since(s, s->last_scan) >= SCAN_MS) { s->last_scan = s->now; scan_notices(s, 1); }
    if (s->dirty && since(s, s->dirty_t) > 3000) { SaveFile f; f.magic = SAVE_MAGIC; f.theme = s->theme; blob_save(SAVE_PATH, &f, sizeof f); s->dirty = 0; }

    /* glitch: a bright band for about 120 ms every 3 to 7 s */
    if (s->glitch_until && (i32)(s->now - s->glitch_until) >= 0) { lv_obj_add_flag(s->glitch, FL_HIDDEN); s->glitch_until = 0; }
    if ((i32)(s->now - s->glitch_next) >= 0) {
        u32 h = 2 + rnd(s) % 7;
        lv_obj_set_size(s->glitch, SCREEN_W, (i32)h); lv_obj_set_pos(s->glitch, 0, (i32)(rnd(s) % (SCREEN_H - h)));
        lv_obj_clear_flag(s->glitch, FL_HIDDEN);
        s->glitch_until = s->now + 120; s->glitch_next = s->now + 3000 + rnd(s) % 4000;
    }
    render(s);
}

/* ---- the app interface ---- */
static void *vox_create(lv_obj_t *root) {
    Vox *s = (Vox *)app_malloc(sizeof(Vox)); if (!s) return 0;
    fill8(s, 0, sizeof(Vox));
    s->rec = (u8 *)app_malloc(NOTICE_REC_SIZE);
    s->now = lv_tick_get(); s->rnd = s->now | 1; s->root = root;
    SaveFile f; if (blob_load(SAVE_PATH, &f, sizeof f) && f.magic == SAVE_MAGIC && f.theme < THEMES) s->theme = (u8)f.theme;

    set_bg_color(root, C_BLACK);
    s->hdr = mk_text(root, 0, 8, SCREEN_W, FT_LOG, C_WHITE, ALIGN_CENTER, "DEATH WATCH // VOX-07");
    s->sub = mk_text(root, 0, 34, SCREEN_W, FT_LOG, C_WHITE, ALIGN_CENTER, "");
    for (u32 r = 0; r < LINES; r++) s->row[r] = mk_text(root, 10, LOG_Y + (i32)r * ROW_H, 236, FT_LOG, C_WHITE, ALIGN_LEFT, "");

    /* corner brackets of the log */
    const i32 l = 3, t = LOG_Y - 6, rgt = SCREEN_W - 3, b = KEY_Y - 6, a = 14, w = 2;
    s->deco[0] = mk_deco(root, l, t, a, w, 0); s->deco[1] = mk_deco(root, l, t, w, a, 0);
    s->deco[2] = mk_deco(root, rgt - a, t, a, w, 0); s->deco[3] = mk_deco(root, rgt - w, t, w, a, 0);
    s->deco[4] = mk_deco(root, l, b - w, a, w, 0); s->deco[5] = mk_deco(root, l, b - a, w, a, 0);
    s->deco[6] = mk_deco(root, rgt - a, b - w, a, w, 0); s->deco[7] = mk_deco(root, rgt - w, b - a, w, a, 0);

    static const char *const KEYS[3] = { "[LOG]", "[SCAN]", "[THEME]" };
    for (int i = 0; i < 3; i++) {
        s->key[i] = mk_box(root, 2 + i * 85, KEY_Y, 82, 52, 10, C_CARD);
        s->key_lab[i] = mk_text(s->key[i], 0, 14, 82, FT_LOG, C_WHITE, ALIGN_CENTER, KEYS[i]);
        lv_obj_add_event_cb(s->key[i], on_key, 0, s);
    }

    s->glitch = mk_deco(root, 0, 0, SCREEN_W, 4, 0); set_bg_opa(s->glitch, 70); lv_obj_add_flag(s->glitch, FL_HIDDEN);
    s->glitch_next = s->now + 2500;
#if SCANLINES
    for (i32 y = 0, i = 0; y < SCREEN_H; y += SCANLINE_STEP, i++) { s->scan[i] = mk_deco(root, 0, y, SCREEN_W, 1, C_BLACK); set_bg_opa(s->scan[i], 110); }
#endif

    apply_theme(s);
    for (u32 i = 0; i < BOOT_N; i++) say(s, BOOT[i]);
    u32 stored = scan_notices(s, 0); s->last_scan = s->now;
    char *p = put(s->tmp, "VOX INTERCEPT ARMED. "); p = putn(p, stored, 1); put(p, " STORED");
    say(s, s->rec ? s->tmp : "VOX INTERCEPT OFFLINE");

    s->timer = lv_timer_create(tick, TICK_MS, s);
    render(s);
    return s;
}

/* the back gesture leaves the archive first, then the app */
static int vox_back(void *st) { Vox *s = (Vox *)st; if (s && s->view_back) { s->view_back = 0; render(s); return 1; } return 0; }

static void vox_destroy(void *st) {
    Vox *s = (Vox *)st; if (!s) return;
    if (s->timer) lv_timer_del(s->timer);
    s->timer = 0;
    if (s->dirty) { SaveFile f; f.magic = SAVE_MAGIC; f.theme = s->theme; blob_save(SAVE_PATH, &f, sizeof f); }
    if (s->rec) app_free(s->rec);
    app_free(s);                                                           /* the widgets are deleted by the hub */
}

APP_EXPORT(vox, "Death Watch", 0, vox_create, vox_back, vox_destroy)
