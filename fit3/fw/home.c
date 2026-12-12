/* SPDX-License-Identifier: GPL-3.0-or-later */
/* home.c: Death Watch firmware loader for the Galaxy Fit3 (SM-R390, R390XXU0AZA3 only).
 *
 * Unlike the .f3x app (fit3/vox.c run by the toolkit's Hub), this code is linked into the free flash of the main image and replaces two stock windows:
 *   window 0x02 (watch face) -> the dossier watch face of six helmet styles (fit3/fw/face.c) becomes the home screen
 *   window 0x07 (app list)   -> the RITES menu: the stock apps as a terminal list, plus the home/menu switches
 * scripts/build_fit3_fw.py puts a b.w at the entry of each stock window function (create, post-enter, event, +0x28, destroy) that jumps to the wrappers below, and copies the stock
 * prologue into DW_TRAMP so that the stock function can still be called. That keeps a way back without reflashing:
 *   - FACE: STOCK / MENU: STOCK in the RITES menu runs the stock window instead of ours (from the next creation of the window; a restart is the sure way)
 *   - safe mode: a boot whose home screen did not live HEALTHY_MS is counted in CFG_PATH; after MAX_FAILS such boots in a row the stock watch face is used
 * The window manager's protocol (queries, LCD events, records) is the one documented in fit3-toolkit docs/details.md section 2.
 *
 * Freestanding C: no libc, no libgcc, no .data/.bss. Per-boot state is one word in the RAM record of window 0x10 (zero in flash, unused by the stock firmware and by this build). */
#include "ui.h"
#include "face.c"
#define FT_LOG ROBOTO_MEDIUM(10)                                  /* the RITES menu keeps the stock font */

#define WF_ID 0x02                                                /* watch face window */
#define MENU_ID 0x07                                              /* app list window */
#define QPANEL_ID 0x48                                            /* quick panel (app_quick_panel_init) */
#define WM_RECORDS 0x200fb4e4u                                    /* RAM copy of the window records, 0x30 bytes each */
#define REC_SCREEN(id) (*(lv_obj_t *volatile *)(WM_RECORDS + (u32)(id) * 0x30u + 0x10u))
#define BOOT_WORD (*(volatile u32 *)(WM_RECORDS + 0x10u * 0x30u + 0x14u))
#define BOOT_MAGIC 0xd3a70000u
#define BOOT_HOME_STOCK 1u                                        /* the current window 0x02 screen is the stock one: route its functions to the stock code */
#define BOOT_MENU_STOCK 2u                                        /* the same for window 0x07 */
#define MENU_ARG_RITES 0x4457u                                    /* wm_open argument: always our menu, whatever MENU: says (the way back from MENU: STOCK) */
#define CFG_PATH "/user/dw_fw.cfg"
#define CFG_MAGIC 0x31465744u                                     /* "DWF1" */
#define BOOT_WINDOW_MS 120000u                                    /* a home creation this soon after boot counts as "the boot" */
#define HEALTHY_MS 20000u                                         /* a home screen alive this long proves the build boots */
#define MAX_FAILS 2u
#define HOME_MAGIC 0x454d4f48u                                    /* "HOME" */
#define MENU_MAGIC 0x5345544eu                                    /* "NTES" */

typedef short i16;
#define USER_DATA(o) (*(void **)((u8 *)(o) + 0x10))              /* lv_obj_t.user_data */

/* ---- trampolines: the relocated prologue of each stock function and a b.w back (written by scripts/build_fit3_fw.py).
 * Until then each one is `movs r0, #0; bx lr`. Index = 5 * window (0 home, 1 menu) + function (create, post, event, x28, destroy). ---- */
#define TR_N 10
#define TR_WORDS 12                                               /* 24 bytes: the moved prologue, a b.w back, the constants of moved literal loads */
__attribute__((section(".dw_tramp"), used, aligned(4))) const u16 DW_TRAMP[TR_N][TR_WORDS] = {
    [0 ... TR_N - 1] = { 0x2000, 0x4770 },
};
typedef u32 (*Fn4)(u32, u32, u32, u32);
#define TRAMP(i) ((Fn4)((u32)&DW_TRAMP[i][0] | 1u))
enum { TR_CREATE, TR_POST, TR_EVENT, TR_X28, TR_DESTROY };
#define TR_HOME(f) (f)
#define TR_MENU(f) (5 + (f))

/* ---- settings and per-boot state ---- */
typedef struct { u32 magic; u8 home_stock, menu_stock, fails, safe; u32 r0, r1; } Cfg;   /* 16 bytes */
static void cfg_load(Cfg *c) {
    if (blob_load(CFG_PATH, c, sizeof *c) && c->magic == CFG_MAGIC) { if (c->home_stock) c->menu_stock = 0; return; }
    fill8(c, 0, sizeof *c); c->magic = CFG_MAGIC;
}
static void cfg_save(const Cfg *c) { blob_save(CFG_PATH, c, sizeof *c); }

static u32 boot_word(void) { u32 v = BOOT_WORD; return (v & 0xffff0000u) == BOOT_MAGIC ? v : BOOT_MAGIC; }
static void boot_set(u32 bit, int on) { u32 v = boot_word(); BOOT_WORD = on ? (v | bit) : (v & ~bit); }
static int is_stock(u32 bit) { return (boot_word() & bit) != 0; }

static void face_cfg_load(SaveFile *f) {                        /* the watch face's settings (fit3/fw/face.c) */
    if (blob_load(SAVE_PATH, f, sizeof *f) && f->magic == SAVE_MAGIC && f->theme < THEMES) return;
    fill8(f, 0, sizeof *f); f->magic = SAVE_MAGIC;
}

/* ================= home: window 0x02 ================= */
typedef struct {
    u32 magic; lv_obj_t *scr; Face *vox;
    lv_timer_t *healthy_t; u8 pending, busy, active, pad;
} Home;

static Home *home_get(void) {
    lv_obj_t *s = REC_SCREEN(WF_ID); if (!s) return 0;
    Home *h = (Home *)USER_DATA(s);
    return h && h->magic == HOME_MAGIC ? h : 0;
}
/* Both stock GUI paths (live and LCD wake) request this popup only for a phone
 * message on the home screen. The LCD path shares its call with other alerts. */
__attribute__((section(".text.hook.message_popup")))
u32 message_popup(u32 op, u32 id, u32 arg, u32 anim, u32 enter, u32 leave, u32 defer) {
    if (op == 5 && id == 0x19 && arg == 0x20116154u && !is_stock(BOOT_HOME_STOCK)) {
        Home *h = home_get();
        if (h && h->vox) {
            Face *s = h->vox;
            s->now = lv_tick_get();
            s->mode = 0;
            style_tabs(s);
            scan_notices(s, 0);
            s->fx_n = 0;
            show(s->fx, 0);
            render(s);
            return 0;
        }
    }
    return F(0x2c225198, u32, (u32,u32,u32,u32,u32,u32,u32))(op,id,arg,anim,enter,leave,defer);
}
/* the boot counted in CFG_PATH survived: clear it */
static void home_healthy(Home *h) {
    if (!h->pending) return;
    h->pending = 0;
    Cfg c; cfg_load(&c); if (c.fails) { c.fails = 0; cfg_save(&c); }
}
static void on_healthy(lv_timer_t *t) {
    Home *h = (Home *)timer_user_data(t);
    h->healthy_t = 0; lv_timer_del(t); home_healthy(h);
}
/* the VOX timer runs only while the home screen is shown and the LCD is on */
static void home_run(Home *h, int on) {
    h->active = on;
    face_run(h->vox, on);
}
static void on_home_screen(lv_event_t *e) {
    Home *h = (Home *)lv_event_get_user_data(e); u32 code = lv_event_get_code(e);
    if (code == EV_DELETE) {
        home_healthy(h);
        if (h->healthy_t) lv_timer_del(h->healthy_t);
        if (h->vox) face_destroy(h->vox);                        /* also restores the screen-off policy */
        h->magic = 0; app_free(h); return;
    }
    if (code != EV_GESTURE || h->busy) return;
    u32 dir = lv_indev_get_gesture_dir(lv_indev_get_act());
    if (h->vox) h->vox->helmet_held = h->vox->helmet_taps = 0;
    if (dir == 4 || dir == 8) {
        if (h->vox && h->vox->mode == 0) { scroll_log(h->vox, dir == 8); ui_gesture_consume(); }
        return;
    }
    if (dir == 1) wm_open(2, MENU_ID, 0, 0xf);
    else if (dir == 2) wm_open(2, QPANEL_ID, 0, 0);
    else return;
    h->busy = 1; motor_once(1, 1); ui_gesture_consume();
}
/* Keep RITES reachable when the left swipe opens the stock app list. */
static void on_rites_shortcut(lv_event_t *e) {
    Home *h = (Home *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_LONG_PRESSED || h->busy) return;
    h->busy = 1;
    wm_open(2, MENU_ID, MENU_ARG_RITES, 0xf);
}
static lv_obj_t *home_build(int pending) {
    lv_obj_t *scr = lv_obj_create(0);
    lv_obj_clear_flag(scr, FL_SCROLLABLE); set_bg_color(scr, C_BLACK); set_bg_opa(scr, 255);
    Home *h = (Home *)app_malloc(sizeof(Home)); if (!h) return scr;
    fill8(h, 0, sizeof(Home)); h->magic = HOME_MAGIC; h->scr = scr;
    USER_DATA(scr) = h;
    h->vox = face_create(scr);                                   /* keeps the display on only with SCREEN: ON (RITES) */
    if (h->vox) lv_obj_add_event_cb(h->vox->tab[0], on_rites_shortcut, EV_LONG_PRESSED, h);
    else mk_text(scr, 14, 150, 228, FT_LOG, C_FG[0], ALIGN_CENTER, "COGITATOR FAULT\nSWIPE UP: RITES");
    if (pending) { h->pending = 1; h->healthy_t = lv_timer_create(on_healthy, HEALTHY_MS, h); }
    lv_obj_add_event_cb(scr, on_home_screen, 0, h);
    return scr;
}

__attribute__((section(".text.entry"))) u32 home_create(u32 a, u32 b, u32 c, u32 d) {
    Cfg cfg; cfg_load(&cfg);
    int pending = 0;
    if (!cfg.home_stock && lv_tick_get() < BOOT_WINDOW_MS) {
        if (cfg.fails >= MAX_FAILS) { cfg.home_stock = 1; cfg.menu_stock = 0; cfg.fails = 0; cfg.safe = 1; }
        else { cfg.fails++; pending = 1; }
        cfg_save(&cfg);
    }
    if (cfg.home_stock) { boot_set(BOOT_HOME_STOCK, 1); return TRAMP(TR_HOME(TR_CREATE))(a, b, c, d); }
    boot_set(BOOT_HOME_STOCK, 0);
    return (u32)home_build(pending);
}
/* (class, kind, data): the window manager's callback; it uses the answers (docs/details.md section 2) */
__attribute__((section(".text.hook.home_event"))) u32 home_event(u32 cls, u32 kind, u32 data, u32 d) {
    if (is_stock(BOOT_HOME_STOCK)) return TRAMP(TR_HOME(TR_EVENT))(cls, kind, data, d);
    cls &= 0xff; kind &= 0xff;
    Home *h = home_get();
    int accepts_short_press = h && h->active && !h->busy && h->vox;
    if (cls == 1 && kind == 6 && accepts_short_press) {
        Face *s = h->vox;
        s->now = lv_tick_get();
        scan_notices(s, 0); /* mark messages already in the inbox before clearing */
        s->helmet_held = s->helmet_taps = 0;
        s->mode = 0;
        style_tabs(s);
        clear_log(s);
        fx_start(s, 'b', FX_BOOT, FX_BOOT_MS);
        return 0;
    }
    if (cls != 0) return 0;
    switch (kind) {
    case 0: wm_set_current(WF_ID); if (h) { h->busy = 0; home_run(h, 1); face_enter(h->vox); } return 0;     /* entered */
    case 1: if (h) { home_run(h, 0); home_healthy(h); } else wm_set_screen_off_disabled(0); return 0;        /* left */
    case 2: if (h) home_run(h, 0); return 0;                                              /* LCD off */
    case 3: if (h) { home_run(h, 1); face_enter(h->vox); } return 0;                       /* LCD on: resume the watch face */
    case 8: return accepts_short_press ? (0x2c4u & ~(1u << 6)) : 0x2c4u;
    }
    return 0;                                                                              /* 6, 7, 9: no swipe-back of the manager's own */
}
__attribute__((section(".text.hook.home_post")))    u32 home_post(u32 a, u32 b, u32 c, u32 d)    { return is_stock(BOOT_HOME_STOCK) ? TRAMP(TR_HOME(TR_POST))(a, b, c, d) : 0; }
__attribute__((section(".text.hook.home_x28")))     u32 home_x28(u32 a, u32 b, u32 c, u32 d)     { return is_stock(BOOT_HOME_STOCK) ? TRAMP(TR_HOME(TR_X28))(a, b, c, d) : 0; }
__attribute__((section(".text.hook.home_destroy"))) u32 home_destroy(u32 a, u32 b, u32 c, u32 d) { return is_stock(BOOT_HOME_STOCK) ? TRAMP(TR_HOME(TR_DESTROY))(a, b, c, d) : 0; }

/* ================= RITES: window 0x07 ================= */
#define APPLIST_TEMPLATE 0x2c30021cu                              /* 12 rows of 12 bytes: u8 kind, pad, s16 window id, char *icon, u16 text id, pad */
#define MN_ROWS 12
#define MN_ROW_H 50
#define MN_GAP 6
#define MN_TOP 44
typedef struct { u8 id; char name[12]; } WinName;
static const WinName MN_NAMES[] = {
    { 0x08, "HEALTH" }, { 0x1c, "MEDIA" }, { 0x22, "FIND PHONE" }, { 0x4a, "WEATHER" }, { 0x4e, "CALENDAR" }, { 0x36, "SETTINGS" },
    { 0x1d, "TIMER" }, { 0x90, "ALARM" }, { 0x4d, "STOPWATCH" }, { 0x2b, "WORLD CLOCK" }, { 0x47, "CAMERA" }, { 0x8c, "CALCULATOR" },
};
typedef struct {
    u32 magic; lv_obj_t *scr, *list, *row[MN_ROWS], *b_face, *l_face, *b_menu, *l_menu, *b_theme, *l_theme, *b_clock, *l_clock, *b_screen, *l_screen, *note;
    lv_obj_t *title, *rule, *section;
    struct { lv_obj_t *box, *label; } key[MN_ROWS + 5];
    i16 win[MN_ROWS]; u8 nrow, nkeys, busy; Cfg cfg; SaveFile face;
} Menu;

static Menu *menu_get(void) {
    lv_obj_t *s = REC_SCREEN(MENU_ID); if (!s) return 0;
    Menu *m = (Menu *)USER_DATA(s);
    return m && m->magic == MENU_MAGIC ? m : 0;
}
static char *put_name(char *b, i32 win) {
    for (u32 i = 0; i < sizeof MN_NAMES / sizeof MN_NAMES[0]; i++) if (MN_NAMES[i].id == win) return put(b, MN_NAMES[i].name);
    static const char HEX[] = "0123456789ABCDEF";
    b = put(b, "WINDOW 0X"); *b++ = HEX[(win >> 4) & 15]; *b++ = HEX[win & 15]; *b = 0; return b;
}
static lv_obj_t *mn_key(Menu *m, i32 y, lv_obj_t **lab, void (*cb)(lv_event_t *)) {
    lv_obj_t *k = mk_box(m->list, 6, y, SCREEN_W - 12, MN_ROW_H, 2, C_KEYBG);
    set_border_width(k, 1);
    *lab = mk_text(k, 12, 13, SCREEN_W - 36, FT_LOG, WHITE_INK, ALIGN_LEFT, "");
    m->key[m->nkeys].box = k;
    m->key[m->nkeys++].label = *lab;
    lv_obj_add_event_cb(k, cb, 0, m);
    return k;
}
/* Each menu uses the same highlight as its watch face, on two dark surfaces. */
static void menu_colors(Menu *m) {
    static const u16 backdrop[THEMES] = { 0x0023, 0x1801, 0x1060, 0x0042, 0x1041, 0x1002 };
    static const u16 panel[THEMES] = { 0x08e9, 0x38c4, 0x31a2, 0x0966, 0x2964, 0x2948 };
    u8 theme = m->face.theme;
    u16 ink = FACE_INK[theme];
    set_bg_color(m->scr, backdrop[theme]);
    set_text_color(m->title, ink);
    set_bg_color(m->rule, ink);
    set_text_color(m->section, ink);
    set_text_color(m->note, WHITE_INK);
    for (u32 i = 0; i < m->nkeys; i++) {
        set_bg_color(m->key[i].box, panel[theme]);
        set_border_color(m->key[i].box, ink);
        set_text_color(m->key[i].label, ink);
    }
}
static void menu_labels(Menu *m) {
    lv_label_set_text(m->l_face, m->cfg.home_stock ? "FACE: STOCK" : "FACE: VOX");
    lv_label_set_text(m->l_menu, m->cfg.menu_stock ? "MENU: STOCK" : "MENU: RITES");
    char b[32]; put(put(b, "HELMET: "), HELMET_NAME[m->face.theme]); lv_label_set_text(m->l_theme, b);
    lv_label_set_text(m->l_clock, m->face.clock12 ? "CLOCK: 12H" : "CLOCK: 24H");
    lv_label_set_text(m->l_screen, m->face.keep_on ? "SCREEN: ON" : "SCREEN: AUTO");
}
/* the watch face's settings: the helmet, the 12 h clock, the screen kept on. The face reads them when it is shown again. */
static void on_face_cfg(lv_event_t *e) {
    Menu *m = (Menu *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    SaveFile f; face_cfg_load(&f);                                 /* the face may have changed the tally or the clock since */
    if (t == m->b_theme) f.theme = (u8)((f.theme + 1) % THEMES);
    else if (t == m->b_clock) f.clock12 ^= 1;
    else if (t == m->b_screen) f.keep_on ^= 1;
    else return;
    blob_save(SAVE_PATH, &f, sizeof f); m->face = f; if (t == m->b_theme) menu_colors(m); motor_once(1, 1); menu_labels(m);
}
static void on_cfg(lv_event_t *e) {
    Menu *m = (Menu *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    if (t == m->b_face) { m->cfg.home_stock ^= 1; if (m->cfg.home_stock) m->cfg.menu_stock = 0; m->cfg.safe = 0; m->cfg.fails = 0; }
    else if (t == m->b_menu) { if (m->cfg.home_stock) { motor_once(4, 1); lv_label_set_text(m->note, "FACE: STOCK NEEDS RITES"); return; } m->cfg.menu_stock ^= 1; }
    else return;
    cfg_save(&m->cfg); motor_once(1, 1); menu_labels(m);
    lv_label_set_text(m->note, "RESTART TO APPLY");
}
static void on_row(lv_event_t *e) {
    Menu *m = (Menu *)lv_event_get_user_data(e); lv_obj_t *t = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED || m->busy) return;
    for (u32 i = 0; i < m->nrow; i++) if (m->row[i] == t) { m->busy = 1; motor_once(1, 1); wm_open(2, m->win[i], 0, 0xf); return; }
}
static void on_menu_screen(lv_event_t *e) {
    Menu *m = (Menu *)lv_event_get_user_data(e); u32 code = lv_event_get_code(e);
    if (code == EV_DELETE) { m->magic = 0; app_free(m); return; }
    if (code == EV_GESTURE && lv_indev_get_gesture_dir(lv_indev_get_act()) == 2) { wm_open(3, -1, 0, BACK_ANIM); ui_gesture_consume(); }
}
static lv_obj_t *menu_build(const Cfg *cfg) {
    lv_obj_t *scr = lv_obj_create(0);
    lv_obj_clear_flag(scr, FL_SCROLLABLE); set_bg_color(scr, C_BLACK); set_bg_opa(scr, 255);
    Menu *m = (Menu *)app_malloc(sizeof(Menu)); if (!m) return scr;
    fill8(m, 0, sizeof(Menu)); m->magic = MENU_MAGIC; m->scr = scr; m->cfg = *cfg; face_cfg_load(&m->face);
    USER_DATA(scr) = m;
    m->title = mk_text(scr, 0, 8, SCREEN_W, FT_LOG, WHITE_INK, ALIGN_CENTER, "// RITES OF ACCESS //");
    m->rule = mk_box(scr, 6, 38, SCREEN_W - 12, 1, 0, C_BLACK);
    lv_obj_t *l = m->list = lv_obj_create(scr);
    lv_obj_set_size(l, SCREEN_W, SCREEN_H - MN_TOP); lv_obj_set_pos(l, 0, MN_TOP);
    set_bg_opa(l, 0); set_border_width(l, 0); set_radius(l, 0); set_pad_all(l, 0); lv_obj_set_scrollbar_mode(l, 0);
    i32 y = 0; char b[TXT_MAX];
    for (u32 k = 0; k < MN_ROWS; k++) {
        const u8 *row = (const u8 *)(APPLIST_TEMPLATE + 12u * k);
        i32 win = *(const i16 *)(row + 2);
        if (row[0] < 1 || row[0] > 12 || win <= 0 || win > 0xa5 || win == WF_ID || win == MENU_ID) continue;
        lv_obj_t *lab; m->row[m->nrow] = mn_key(m, y, &lab, on_row); m->win[m->nrow++] = (i16)win;
        char *p = put(b, ">> "); put_name(p, win); lv_label_set_text(lab, b);
        y += MN_ROW_H + MN_GAP;
    }
    y += 10;
    m->section = mk_text(l, 12, y, SCREEN_W - 24, FT_LOG, WHITE_INK, ALIGN_LEFT, "-- COGITATOR CFG --"); y += 30;
    m->b_theme = mn_key(m, y, &m->l_theme, on_face_cfg); y += MN_ROW_H + MN_GAP;
    m->b_clock = mn_key(m, y, &m->l_clock, on_face_cfg); y += MN_ROW_H + MN_GAP;
    m->b_screen = mn_key(m, y, &m->l_screen, on_face_cfg); y += MN_ROW_H + MN_GAP;
    m->b_face = mn_key(m, y, &m->l_face, on_cfg); y += MN_ROW_H + MN_GAP;
    m->b_menu = mn_key(m, y, &m->l_menu, on_cfg); y += MN_ROW_H + MN_GAP;
    m->note = mk_text(l, 12, y, SCREEN_W - 24, FT_LOG, WHITE_INK, ALIGN_LEFT, cfg->safe ? "SAFE MODE TRIPPED" : "");
    mk_box(l, 0, y + 40, 1, 1, 0, C_BLACK);                     /* room under the last line */
    menu_colors(m); menu_labels(m);
    lv_obj_add_event_cb(scr, on_menu_screen, 0, m);
    return scr;
}

__attribute__((section(".text.hook.menu_create"))) u32 menu_create(u32 a, u32 b, u32 c, u32 d) {
    Cfg cfg; cfg_load(&cfg);
    int stock = cfg.menu_stock && !cfg.home_stock && (a & 0xffffu) != MENU_ARG_RITES;
    boot_set(BOOT_MENU_STOCK, stock);
    if (stock) return TRAMP(TR_MENU(TR_CREATE))(a, b, c, d);
    return (u32)menu_build(&cfg);
}
__attribute__((section(".text.hook.menu_event"))) u32 menu_event(u32 cls, u32 kind, u32 data, u32 d) {
    if (is_stock(BOOT_MENU_STOCK)) return TRAMP(TR_MENU(TR_EVENT))(cls, kind, data, d);
    cls &= 0xff; kind &= 0xff;
    if (cls != 0) return 0;
    if (kind == 0) {
        wm_set_current(MENU_ID);
        Menu *m = menu_get();
        if (m) {
            m->busy = 0;
            face_cfg_load(&m->face);
            menu_labels(m); menu_colors(m);
        }
        return 0;
    }
    if (kind == 8) return 0x2c4;
    return 0;
}
__attribute__((section(".text.hook.menu_post")))    u32 menu_post(u32 a, u32 b, u32 c, u32 d)    { return is_stock(BOOT_MENU_STOCK) ? TRAMP(TR_MENU(TR_POST))(a, b, c, d) : 0; }
__attribute__((section(".text.hook.menu_x28")))     u32 menu_x28(u32 a, u32 b, u32 c, u32 d)     { return is_stock(BOOT_MENU_STOCK) ? TRAMP(TR_MENU(TR_X28))(a, b, c, d) : 0; }
__attribute__((section(".text.hook.menu_destroy"))) u32 menu_destroy(u32 a, u32 b, u32 c, u32 d) { return is_stock(BOOT_MENU_STOCK) ? TRAMP(TR_MENU(TR_DESTROY))(a, b, c, d) : 0; }
