/* SPDX-License-Identifier: GPL-3.0-or-later */
/* face.c: the watch face of the firmware mode (window 0x02, created by fit3/fw/home.c), an Inquisitorial dossier for one of six helmet patterns.
 *
 * Six helmet-specific headers share a live RTC, battery, notification log, CHRONO and TALLY.
 * Every text uses the pixel fonts of fit3/fw/fonts.h (JetBrains Mono; Hangul from Fusion Pixel 12px Monospaced KR), some doubled, through an lv_font_t of our
 * own (PixFont). Colours come in four brightness steps per helmet (ACC: what just arrived; FG: the clock, older notifications; MID: calm labels; DIM: quiet).
 * Settings (helmet, 12 h clock, screen kept on) are in /user/dw_face.sav; the RITES menu (fit3/fw/home.c) changes them and the face reads them when shown.
 * Full-screen CRT animations (scripts/gen_fit3_fx.py) play at boot and when a notification arrives. Freestanding: no libc, no .data/.bss. */
#include "fonts.h"
#include "text.h"

/* ---- firmware functions not in ui.h (R390XXU0AZA3 only; fit3/README.md) ---- */
#define notice_group(buf, slot, count) F(0x2c0eb6f4, u32, (void *, u32, u8 *))(buf, slot, count)
#define fetch_notice(buf, group, index, count) F(0x2c0ed1f8, u32, (void *, u32, u32, u32, void *))(buf, 1, group, index, count)
#define set_border_color(o, c)                 F(0x2c27d584, void, (lv_obj_t *, u16, u32))(o, c, 0)
#define wm_touch_keepalive()                   F(0x2c224f2c, void, (void))()
#define wm_set_screen_off_disabled(v)          F(0x2c224d60, void, (u32))(v)
#define rtc_get_time(out)                      F(0x2c0cb8f4, void, (i32 *))(out)   /* [1] s, [2] min, [3] h, [4] day, [5] month, [6] year, [7] weekday (0x2c0cc040 logs them) */
/* The battery record (store-B key 0x30, 36 bytes) that the charger event 0x2c0c6f60 writes through 0x2c0eac3c: +0x14 is the percent as a float
   ('EVT_SYSTEM_CHARGER status:%d, percent:%d, ...' converts that same s0). Its getter 0x2c0eacd8 returns the float in s0, which this soft-float
   loader cannot take (read as an integer it gave garbage, shown as 0 %), so the record is copied with the store's own reader and the float decoded here. */
#define store_read(key, buf, n)                F(0x2c0eaeec, void, (u32, void *, u32))(key, buf, n)   /* n must be the record size, or it asserts */
#define steps_today() F(0x2c0ca478, u32, (void))() /* local daily-activity step summary, read under the stock mutex */
#define STATUS_MS 1000u
#define BAT_KEY 0x30
#define BAT_SIZE 36
#define BAT_PERCENT 0x14
#define lv_timer_pause(t)                      F(0x2c28a61c, void, (lv_timer_t *))(t)
#define lv_timer_resume(t)                     F(0x2c28a626, void, (lv_timer_t *))(t)
#define SYS_LANG (*(volatile u8 *)0x200fafe0)                                   /* index into the 69 language packs (0x2c30d1ec): 28 = language_ko.res */
#define LANG_KO 28
#define ALIGN_RIGHT 3 /* LV_TEXT_ALIGN_RIGHT in LVGL 8 */

#define NOTICE_REC_SIZE 0x600
#define NOTICE_SEQ 0x124
#define NOTICE_TITLE 0x1b8
#define NOTICE_TEXT 0x25a
#define NOTICE_GROUP_ID 0x118
#define TICK_MS 50
#define SCAN_MS 5000
#define ROWS 4
#define LOG_HISTORY 32
#define TAP_GAP_MS 400u
#define SAVE_PATH "/user/dw_face.sav"
#define SAVE_MAGIC 0x33465744u                                                  /* "DWF3" */

/* ---- helmets ---- */
#define THEMES 6
static const char *const HELMET_NAME[THEMES] = { "ASSAULT", "VANGUARD", "HEAVY", "GREY KNIGHT", "STEEL CHAOS", "SKULL" };
static const u16 C_ACC[THEMES]  = { 0xd73f, 0xfeb9, 0xdf9a, 0xff99, 0xffdd, 0xf79e };   /* pale: what just arrived */
static const u16 C_FG[THEMES]   = { 0x857e, 0xf40e, 0x8e4f, 0xf68b, 0xe6f9, 0xc65a };   /* bright: the clock, older notifications */
static const u16 C_MID[THEMES]  = { 0x5bf7, 0xc30b, 0x5c8a, 0xbd08, 0xacf1, 0x8c93 };   /* calm: labels, tabs, system lines */
static const u16 C_DIM[THEMES]  = { 0x328f, 0x9289, 0x3b06, 0x8366, 0x6b2b, 0x5b0d };   /* quiet: older system lines, headers of the log */
static const u16 FACE_INK[THEMES] = { 0x74ff, 0xfbae, 0xedea, 0x6ed9, 0xd5b0, 0xc5f5 };
#define PAPER 0x0041
#define WHITE_INK 0xf77c
#define MUTED 0x9cf4
#define DIVIDER 0x31c7
/* Coordinates in the approved 256 x 402 layouts. */
typedef struct { u8 hx, hy, dx, dy, bx, by, centered; } Layout;
static const Layout LAYOUT[THEMES] = {
    {69,70,16,199,181,18,0}, {109,74,21,200,185,18,0},
    {71,158,14,58,182,59,0}, {84,71,0,200,183,18,1},
    {78,163,16,64,183,18,0}, {76,71,0,202,183,18,1},
};
#define C_BRASS 0xb449
#define C_BRASSD 0x5a24
#define C_KEYBG 0x0840

/* ---- animations (scripts/gen_fit3_fx.py, scripts/gen_fit3_helmet.py) ---- */
#define IMG_DIR "P:/nand/system/image/dw_"
#define FX_BOOT 8
#define FX_NOTE 4
#define FX_BOOT_MS 110
#define FX_NOTE_MS 90
#define FX_BOOT_UNTIL 120000u                                                   /* the boot animation: a face made this soon after boot */
#define HELMET_HOLD_MS 5000u
#define EV_PRESS_LOST 3
#define EV_RELEASED 8
#define FL_PRESS_LOCK (1u << 13)
#define SPIN_FRAMES 16
#define SPIN_MS (2000u / SPIN_FRAMES)

static const u8 PRESET_MIN[6] = { 0, 1, 3, 5, 10, 25 };
static const char *const MONTHS[12] = { "Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec." };

/* ================= pixel fonts ================= */
/* lv_font_t and lv_font_glyph_dsc_t of the LVGL 8.3 in R390XXU0AZA3 (LV_USE_LARGE_COORD; lv_font_get_glyph_dsc_fmt_txt 0x2c288d70 writes the glyph fields) */
typedef struct VFont VFont;
typedef struct { const VFont *resolved; u16 adv_w, box_w, box_h; short ofs_x, ofs_y; u8 flags, pad; } VGlyph;
struct VFont {
    int (*glyph)(const VFont *f, VGlyph *g, u32 letter, u32 next);
    const u8 *(*bitmap)(const VFont *f, u32 letter);
    i32 line_height, base_line; u8 subpx; signed char ul_pos, ul_thick; u8 pad; const void *dsc; const VFont *fallback; void *user_data;
};
#ifdef __arm__
typedef char vfont_is_32_bytes[sizeof(VFont) == 32 ? 1 : -1];
#endif
#define PF_BMP 96                                                               /* the largest glyph: PF_CLOCK doubled, 22 x 28 dots */
typedef struct { VFont f; const PFont *pf; void *hg; u8 scale, hangul, narrow, pad; u8 bmp[PF_BMP]; } PixFont;   /* narrow: '.' and ' ' take half a cell; hg: the Hangul file */

/* ---- Hangul: the large tables are a file on the watch (fit3/fw/dw_hg.bin), read a glyph at a time ----
 * The loader lives in flash whose bytes the stock firmware also copies into RAM as the initial values of its variables (the boot copies 0x2c3a03a4..0x2c3b6ff8
 * to 0x200e7688..0x200fe2dc; our "free" flash is the middle of it, zeros in stock). A loader longer than 38,996 bytes (v0.5.0, installed on a watch) made the
 * update fail at 25 % and roll back, so it stays well under that: the 27 KB of Hangul tables are read from storage through LVGL's file system, and the last
 * HG_CACHE glyphs are kept. A missing or different file shows '?' for Hangul. */
#define lv_fs_open(f, path, mode) F(0x2c28c544, u32, (void *, const char *, u32))(f, path, mode)
#define lv_fs_read(f, buf, n, br) F(0x2c28c274, u32, (void *, void *, u32, u32 *))(f, buf, n, br)
#define lv_fs_seek(f, pos, wh)    F(0x2c28c424, u32, (void *, u32, u32))(f, pos, wh)
#define lv_fs_close(f)            F(0x2c28c234, u32, (void *))(f)
#define HG_PATH "P:/nand/system/image/dw_hg.bin"
#define HG_CACHE 48
typedef struct { u32 file[4]; u8 ok, next, pad[2]; u16 cp[HG_CACHE]; u16 rows[HG_CACHE][HG_GLYPH_ROWS]; } HgReader;   /* file: lv_fs_file_t */
static int hg_read(HgReader *g, u32 off, void *buf, u32 n) {
    u32 br = 0;
    return !lv_fs_seek(g->file, off, 0) && !lv_fs_read(g->file, buf, n, &br) && br == n;
}
static void hg_open(HgReader *g) {
    fill8(g, 0, sizeof *g);
    if (lv_fs_open(g->file, HG_PATH, 2)) return;                                /* LV_FS_MODE_RD */
    u32 h[2] = { 0, 0 };
    if (hg_read(g, 0, h, 8) && h[0] == HGF_MAGIC && h[1] == HGF_CRC) g->ok = 1; else lv_fs_close(g->file);
}
static void hg_close(HgReader *g) { if (g->ok) lv_fs_close(g->file); g->ok = 0; }
/* the 11 rows of a Hangul syllable or jamo (scripts/gen_fit3_hangul.py decode() is the same algorithm) */
static int hg_rows(HgReader *g, u32 cp, u16 *r) {
    if (!g || !tx_hangul(cp)) return 0;
    for (u32 i = 0; i < HG_CACHE; i++) if (g->cp[i] == cp) { mcopy(r, g->rows[i], sizeof g->rows[i]); return 1; }
    if (!g->ok) return 0;
    u8 t[HG_GLYPH_ROWS];                                                        /* the row indices: 6 of the top, 5 of the bottom */
    if (cp - 0xac00u < 11172u) {
        u32 s = cp - 0xac00u, lv = s / 28u, v = lv % 21u; u8 b = 0; u16 ti = 0, bi = 0;
        if (!hg_read(g, HGF_SYL + s, &b, 1) || !hg_read(g, HGF_LV_TOP + 2u * (HG_LV_START[lv] + (b & 7u)), &ti, 2)
            || !hg_read(g, HGF_VT_BOT + 2u * (HG_VT_START[v * 28u + s % 28u] + (u32)(b >> 3)), &bi, 2)
            || !hg_read(g, HGF_TOP + 6u * ti, t, 6) || !hg_read(g, HGF_BOT + 5u * bi, t + 6, 5)) return 0;
    } else if (!hg_read(g, HGF_JAMO + 11u * (cp - 0x3131u), t, 11)) return 0;
    for (u32 i = 0; i < HG_GLYPH_ROWS; i++) r[i] = HG_ROWS[t[i]];
    g->cp[g->next] = (u16)cp; mcopy(g->rows[g->next], r, sizeof g->rows[0]); g->next = (u8)((g->next + 1) % HG_CACHE);
    return 1;
}
static i32 pf_find(const PFont *pf, u32 cp) {
    i32 lo = 0, hi = (i32)pf->n - 1;
    while (lo <= hi) { i32 m = (lo + hi) / 2; u32 c = pf->cp[m]; if (c == cp) return m; if (c < cp) lo = m + 1; else hi = m - 1; }
    return -1;
}
static i32 pf_index(const PFont *pf, u32 cp) { i32 k = pf_find(pf, cp); if (k < 0) k = pf_find(pf, ' '); return k < 0 ? 0 : k; }
static int pf_glyph(const VFont *f, VGlyph *g, u32 letter, u32 next) {
    (void)next;
    const PixFont *p = (const PixFont *)f; u32 s = p->scale;
    if (p->hangul && tx_hangul(letter) && p->hg && ((HgReader *)p->hg)->ok) {  /* 12 x 11 dots; the baseline is above the last two rows */
        g->adv_w = (u16)(12 * s); g->box_w = (u16)(12 * s); g->box_h = (u16)(11 * s); g->ofs_x = 0; g->ofs_y = (short)(-2 * (i32)s);
    } else {
        const PFont *pf = p->pf;
        g->adv_w = (u16)(pf->w * s); g->box_w = (u16)(pf->w * s); g->box_h = (u16)(pf->h * s); g->ofs_x = 0; g->ofs_y = (short)(-(i32)(pf->h - pf->base) * (i32)s);
        if (p->narrow && (letter == '.' || letter == ' ')) { g->adv_w = (u16)(pf->w * s / 2); g->ofs_x = (short)(-(i32)(pf->w * s / 4)); }   /* the dot of the cell is in its middle */
    }
    g->flags = (u8)((g->flags & ~31u) | 1u);                                    /* 1 bpp, not a placeholder */
    return 1;
}
static const u8 *pf_bitmap(const VFont *f, u32 letter) {
    PixFont *p = (PixFont *)f; u32 s = p->scale, w, h; u16 rows[16];
    if (p->hangul && hg_rows((HgReader *)p->hg, letter, rows)) { w = 12; h = 11; }
    else {
        const PFont *pf = p->pf; const u8 *b = pf->bits + (u32)pf_index(pf, tx_hangul(letter) ? '?' : letter) * pf->h * pf->bpr; w = pf->w; h = pf->h;
        for (u32 y = 0; y < h; y++) { u32 r = 0; for (u32 k = 0; k < pf->bpr; k++) r = r << 8 | b[y * pf->bpr + k]; rows[y] = (u16)r; }
    }
    fill8(p->bmp, 0, PF_BMP); u32 bit = 0;                                       /* rows of dots, most significant bit first, no padding between rows */
    for (u32 y = 0; y < h; y++)
        for (u32 sy = 0; sy < s; sy++)
            for (u32 x = 0; x < w; x++) {
                u32 on = rows[y] >> (w - 1 - x) & 1u;
                for (u32 sx = 0; sx < s; sx++, bit++) if (on && bit < PF_BMP * 8) p->bmp[bit >> 3] |= (u8)(0x80u >> (bit & 7));
            }
    return p->bmp;
}
static const void *pf_init(PixFont *p, const PFont *pf, u32 scale, int hangul, int narrow) {
    fill8(p, 0, sizeof *p); p->pf = pf; p->scale = (u8)scale; p->hangul = (u8)hangul; p->narrow = (u8)narrow;
    i32 asc = pf->base, desc = pf->h - pf->base;
    if (hangul) { if (asc < 9) asc = 9; if (desc < 2) desc = 2; }
    p->f.glyph = pf_glyph; p->f.bitmap = pf_bitmap;
    p->f.line_height = (asc + desc) * (i32)scale; p->f.base_line = desc * (i32)scale;
    return &p->f;
}

/* ================= state ================= */
/* Remember the visible queue-sized tail of each actual notification group. */
typedef struct NoticeGroup {
    struct NoticeGroup *next;
    u32 id, keys[TX_QUEUE];
    u8 n, active;
} NoticeGroup;
typedef struct { u32 magic; u8 theme, clock12, keep_on, pad; u32 tally; } SaveFile;
typedef struct {
    u32 magic;
    u8 theme, clock12, keep_on, mode;                                           /* mode 0 VOX, 1 CHRONO, 2 TALLY */
    u32 tally;
    Line hist[LOG_HISTORY]; u8 hist_n, hist_next, scroll_back; LineQ q; Line cur; u32 cur_len; u8 typing, ch_run, ch_preset, dirty;
    u32 ch_ms, ch_ref, now, last_scan, dirty_t;
    NoticeGroup *groups; u8 *rec;
    char tmp[128], vox_hm[6];
    lv_obj_t *head, *plate, *helm, *date, *clock, *ampm, *battery, *bat_fill, *pct, *steps, *rule, *logtitle, *voxhdr, *row[ROWS];
    lv_obj_t *tab[3], *tab_lab[3], *big, *sub, *key[2], *key_lab[2], *fx;
    lv_timer_t *timer, *spin_timer;
    u8 helmet_held, helmet_taps; u32 helmet_press_t, helmet_tap_t;
    u8 fx_kind, fx_i, fx_n, spin_i; u32 fx_t, fx_ms, spin_t, status_t;
    char c_date[20], c_clock[12], c_ampm[4], c_pct[6], c_steps[20], c_vox[32],  c_row[ROWS][TX_LINE_BYTES + 2], c_big[10], c_sub[24];
    PixFont f_clock2, f_pct, f_small2, f_label, f_tab, f_log;
    HgReader hg;
} Face;

/* ---- small helpers ---- */
static void txt(lv_obj_t *lab, char *cache, u32 cap, const char *t) {          /* set a label only when its text changes */
    u32 i = 0;
    while (i < cap - 1 && t[i] && cache[i] == t[i]) i++;
    if (cache[i] == t[i]) return;
    for (i = 0; i < cap - 1 && t[i]; i++) cache[i] = t[i];
    cache[i] = 0; lv_label_set_text(lab, cache);
}
#define TXT(lab, cache, t) txt(lab, cache, sizeof cache, t)
static void show(lv_obj_t *o, int on) { if (on) lv_obj_clear_flag(o, FL_HIDDEN); else lv_obj_add_flag(o, FL_HIDDEN); }
static char *put2(char *p, u32 v) { return putn(p, v % 100u, 2); }

static void settings_load(Face *s) {
    SaveFile f;
    if (blob_load(SAVE_PATH, &f, sizeof f) && f.magic == SAVE_MAGIC && f.theme < THEMES) { s->theme = f.theme; s->clock12 = f.clock12 & 1; s->keep_on = f.keep_on & 1; s->tally = f.tally; }
}
static void settings_save(Face *s) {
    SaveFile f = { SAVE_MAGIC, s->theme, s->clock12, s->keep_on, 0, s->tally };
    blob_save(SAVE_PATH, &f, sizeof f); s->dirty = 0;
}

/* ---- full-screen animation and helmet ---- */
static void img_file(lv_obj_t *o, u8 kind, u32 theme, u32 i) {
    if (kind == 'b' && i < 2) theme = 0;
    char p[48], *b = put(p, IMG_DIR); *b++ = (char)kind; *b++ = (char)('0' + theme); b = put2(b, i); put(b, ".bin");
    lv_img_set_src(o, p);                                                       /* LVGL copies a file path; a missing file draws nothing */
}
static void fx_start(Face *s, u8 kind, u32 frames, u32 ms) {
    s->fx_kind = kind; s->fx_n = (u8)frames; s->fx_i = 0; s->fx_ms = ms; s->fx_t = s->now;
    img_file(s->fx, kind, s->theme, 0); show(s->fx, 1);
}
static void spin_tick(lv_timer_t *tm) {
    Face *s = (Face *)timer_user_data(tm);
    u32 frames = (lv_tick_get() - s->spin_t) / SPIN_MS;
    s->spin_t += frames * SPIN_MS;
    u8 next = (u8)((s->spin_i + frames) % SPIN_FRAMES);
    if (next != s->spin_i) {
        s->spin_i = next;
        img_file(s->helm, 'h', s->theme, next);
    }
}
static void anim_step(Face *s) {
    if (s->fx_n && s->now - s->fx_t >= s->fx_ms) {
        s->fx_t = s->now;
        if (++s->fx_i < s->fx_n) img_file(s->fx, s->fx_kind, s->theme, s->fx_i); else { s->fx_n = 0; show(s->fx, 0); }
    }

}

/* ---- notifications ---- */
static u32 text_hash(u32 h, const u8 *text, u32 size) {
    for (u32 i = 0; i < size && text[i]; i++) h = (h ^ text[i]) * 16777619u;
    return h;
}

static void queue_notice(Face *s) {
    char *b = tx_convert(s->tmp, s->rec + NOTICE_TITLE, 0xa2, 40, 15 * TX_CW_ASCII);
    for (char *q = s->tmp; q < b; q++) if (*q == '\n') *q = ' ';
    *b++ = ':'; *b++ = ' ';
    tx_convert(b, s->rec + NOTICE_TEXT, 0x222, (u32)(s->tmp + sizeof s->tmp - b), TX_QUEUE * TX_LINE_W);
    tx_wrap(&s->q, s->tmp, 1);
}

/* Group enumeration takes a slot; fetching a message requires its 32-bit group ID. */
static int read_group(Face *s, NoticeGroup *group) {
    u8 count = 0;
    if (!fetch_notice(s->rec, group->id, 0, &count) || !count) return 0;
    u32 keys[TX_QUEUE], used = 0, n = 0;
    int added = 0;
    for (u32 i = count > TX_QUEUE ? count - TX_QUEUE : 0; i < count; i++) {
        u8 current = 0;
        if (i && (!fetch_notice(s->rec, group->id, i, &current) || i >= current)) break;
        if (!s->rec[NOTICE_TITLE] && !s->rec[NOTICE_TEXT]) continue;
        u32 hash = text_hash(*(u32 *)(s->rec + NOTICE_SEQ), s->rec + NOTICE_TITLE, 0xa2);
        hash = text_hash(~hash, s->rec + NOTICE_TEXT, 0x222);
        keys[n++] = hash;
        u32 j = 0;
        while (j < group->n && ((used & (1u << j)) || group->keys[j] != hash)) j++;
        if (j < group->n) used |= 1u << j;
        else { queue_notice(s); added = 1; }
    }
    mcopy(group->keys, keys, n * sizeof(keys[0]));
    group->n = (u8)n;
    return added;
}

static void scan_notices(Face *s, int announce) {
    if (!s->rec) return;
    int added = 0;
    u8 groups = 0;
    for (NoticeGroup *g = s->groups; g; g = g->next) g->active = 0;
    for (u32 slot = 0; !slot || slot < groups; slot++) {
        if (!notice_group(s->rec, slot, &groups)) break;
        u32 id = *(u32 *)(s->rec + NOTICE_GROUP_ID);
        NoticeGroup *g = s->groups;
        while (g && g->id != id) g = g->next;
        if (!g) {
            g = (NoticeGroup *)app_malloc(sizeof *g);
            if (!g) break;
            g->id = id; g->n = 0; g->next = s->groups; s->groups = g;
        }
        g->active = 1;
        added |= read_group(s, g);
    }
    NoticeGroup **link = &s->groups;
    while (*link) {
        NoticeGroup *g = *link;
        if (g->active) link = &g->next;
        else { *link = g->next; app_free(g); }
    }
    if (added) {
        i32 rt[12]; fill8(rt, 0, sizeof rt); rtc_get_time(rt);
        put2(put(put2(s->vox_hm, (u32)rt[3]), ":"), (u32)rt[2]);
        if (announce) fx_start(s, 'n', FX_NOTE, FX_NOTE_MS);
    }
    s->last_scan = s->now;
}

/* ================= drawing ================= */
static void place_clock(Face *s) {
    const Layout *l = &LAYOUT[s->theme];
    int width = 8 * PF_CLOCK.w * 2;
    int x = l->centered ? (SCREEN_W-width-(s->clock12 ? 24 : 0))/2 : l->dx;
    lv_obj_set_pos(s->clock, x, l->dy+25);
    lv_obj_set_pos(s->ampm, x+width+6, l->dy+38);
}
static void apply_theme(Face *s) {
    u32 t = s->theme;
    const Layout *l = &LAYOUT[t];
    lv_label_set_text(s->head, HELMET_NAME[t]); /* also readable in a build without artwork */
    set_text_color(s->head, FACE_INK[t]);
    img_file(s->plate, 'p', t, 0);
    lv_obj_set_pos(s->helm, l->hx, l->hy);
    lv_obj_set_pos(s->date, l->dx, l->dy);
    lv_obj_set_width(s->date, l->centered ? SCREEN_W : 162);
    set_text_align(s->date, l->centered ? ALIGN_CENTER : ALIGN_LEFT);
    lv_obj_set_pos(s->battery, l->bx, l->by+2);
    lv_obj_set_pos(s->pct, l->bx+24, l->by);
    set_border_color(s->battery, FACE_INK[t]); set_bg_color(s->bat_fill, FACE_INK[t]);
    set_text_color(s->logtitle, FACE_INK[t]); set_bg_color(s->rule, FACE_INK[t]); set_text_color(s->ampm, FACE_INK[t]);
    set_text_color(s->big, WHITE_INK); set_text_color(s->sub, MUTED);
    for (int i=0; i<2; i++) set_text_color(s->key_lab[i], FACE_INK[t]);
    img_file(s->helm, 'h', t, s->spin_i);
}
static void style_tabs(Face *s) {
    u32 t = s->theme;
    for (int i = 0; i < 3; i++) {
        int a = i == s->mode;
        set_border_width(s->tab[i], 1); set_border_color(s->tab[i], a ? FACE_INK[t] : DIVIDER);
        set_bg_color(s->tab[i], a ? FACE_INK[t] : PAPER);
        set_text_color(s->tab_lab[i], a ? PAPER : MUTED);
    }
    int vox = s->mode == 0;
    show(s->logtitle, vox); show(s->voxhdr, vox);
    for (int r = 0; r < ROWS; r++) show(s->row[r], vox);
    show(s->big, !vox); show(s->sub, !vox); show(s->key[0], !vox); show(s->key[1], !vox);
    if (s->mode == 1) { lv_label_set_text(s->key_lab[0], s->ch_run ? "STOP" : "GO"); lv_label_set_text(s->key_lab[1], "SET"); }
    if (s->mode == 2) { lv_label_set_text(s->key_lab[0], "+1"); lv_label_set_text(s->key_lab[1], "-1"); }
}

/* IEEE-754 single (the bits of the stored float) -> 0..100, rounded half up; negative, NaN or not set -> 0, over 100 -> 100 */
static u32 float_percent(u32 bits)
{
    u32 e = bits >> 23 & 0xffu, m = (bits & 0x7fffffu) | 0x800000u;
    if (bits >> 31 || e < 126u || e == 0xffu) return 0;                   /* negative, below 0.5, NaN */
    if (e > 133u) return 100u;                                             /* 128 and over */
    u32 v = (((m << 1) >> (150u - e)) + 1u) >> 1;                       /* value * 2, then rounded half up */
    return v > 100u ? 100u : v;
}

static u32 battery_percent(void)
{
    u8 rec[BAT_SIZE];
    for (u32 i = 0; i < BAT_SIZE; i++) rec[i] = 0;
    store_read(BAT_KEY, rec, BAT_SIZE);
    return float_percent((u32)rec[BAT_PERCENT] | (u32)rec[BAT_PERCENT+1] << 8 | (u32)rec[BAT_PERCENT+2] << 16 | (u32)rec[BAT_PERCENT+3] << 24);
}

static void render(Face *s) {
    u32 t = s->theme; char b[40], *p;
    i32 rt[12]; fill8(rt, 0, sizeof rt); rtc_get_time(rt);
    u32 h = (u32)rt[3], mi = (u32)rt[2], se = (u32)rt[1], d = (u32)rt[4], mo = (u32)rt[5], y = (u32)rt[6];
    int ok = h < 24u && mi < 60u && se < 60u;
    if (ok && mo - 1u < 12u && d - 1u < 31u) {
        if (SYS_LANG == LANG_KO) { p = putn(b, y, 4); p = put(p, ". "); p = put2(p, mo); p = put(p, ". "); put2(p, d); }
        else { p = put(b, MONTHS[mo - 1]); p = put(p, " "); p = putn(p, d, 1); p = put(p, ". "); putn(p, y, 4); }
    } else put(b, "----. --. --");
    TXT(s->date, s->c_date, b);
    if (ok) {
        u32 hh = s->clock12 ? (h % 12u ? h % 12u : 12u) : h;
        p = put2(b, hh); p = put(p, ":"); p = put2(p, mi); p = put(p, ":"); put2(p, se);
        TXT(s->clock, s->c_clock, b);
        TXT(s->ampm, s->c_ampm, s->clock12 ? (h < 12u ? "AM" : "PM") : "");
    } else { TXT(s->clock, s->c_clock, "--:--:--"); TXT(s->ampm, s->c_ampm, ""); }

    if (s->now - s->status_t >= STATUS_MS) {
        s->status_t = s->now;
        u32 bat = battery_percent();
        lv_obj_set_size(s->bat_fill, (i32)(16u * bat / 100u), 6);
        p = putn(b, bat, 1); put(p, "%"); TXT(s->pct, s->c_pct, b);
        putn(put(b, "STEPS "), steps_today(), 1);
        TXT(s->steps, s->c_steps, b);
    }

    if (s->mode == 0) {
        if (s->clock12 && s->vox_hm[0]) {
            u32 hour = (s->vox_hm[0]-'0')*10u + s->vox_hm[1]-'0';
            p = put2(b, hour % 12u ? hour % 12u : 12u);
            p = put(p, s->vox_hm+2); put(p, hour < 12 ? " AM" : " PM");
        } else put(b, s->vox_hm[0] ? s->vox_hm : "--:--");
        TXT(s->voxhdr, s->c_vox, b);
        for (u32 r = 0; r < ROWS; r++) {
            lv_obj_t *lab = s->row[r];
            if (s->scroll_back || r < ROWS - 1) {
                i32 idx = (i32)s->hist_n - (i32)(ROWS - 1) + (i32)r - s->scroll_back;
                if (idx < 0) { TXT(lab, s->c_row[r], ""); continue; }
                const Line *l = &s->hist[(s->hist_next + LOG_HISTORY - s->hist_n + (u32)idx) % LOG_HISTORY];
                int old = r + 2 < ROWS;                                        /* not the newest history line: one step quieter */
                TXT(lab, s->c_row[r], l->t); set_text_color(lab, l->accent ? (old ? MUTED : WHITE_INK) : (old ? MUTED : FACE_INK[t]));
            } else if (s->typing) {
                char lb[TX_LINE_BYTES + 2]; mcopy(lb, s->cur.t, s->cur_len); lb[s->cur_len] = '_'; lb[s->cur_len + 1] = 0;
                TXT(lab, s->c_row[r], lb); set_text_color(lab, s->cur.accent ? WHITE_INK : FACE_INK[t]);
            } else { TXT(lab, s->c_row[r], ((s->now / 500) & 1) ? "> _" : "> "); set_text_color(lab, MUTED); }
        }
    } else if (s->mode == 1) {
        u32 ms = s->ch_ms + (s->ch_run ? s->now - s->ch_ref : 0), pm = PRESET_MIN[s->ch_preset], target = pm * 60000u;
        u32 disp = target ? (ms < target ? (target - ms + 999u) / 1000u : 0) : ms / 1000u;
        p = put2(b, disp / 60u); p = put(p, ":"); put2(p, disp % 60u); TXT(s->big, s->c_big, b);
        if (pm) { p = put(b, "COUNTDOWN "); p = putn(p, pm, 1); put(p, "M"); } else put(b, "STOPWATCH");
        TXT(s->sub, s->c_sub, b);
    } else {
        putn(b, s->tally % 10000u, 4); TXT(s->big, s->c_big, b); TXT(s->sub, s->c_sub, "TALLY");
    }
}

/* ================= input ================= */
static u8 scroll_limit(Face *s) {
    return s->hist_n >= ROWS ? s->hist_n - (ROWS - 1) : 0;
}
static void scroll_log(Face *s, int older) {
    int offset = s->scroll_back + (older ? ROWS - 1 : 1 - ROWS);
    u8 limit = scroll_limit(s);
    s->scroll_back = offset < 0 ? 0 : offset > limit ? limit : (u8)offset;
    render(s);
}
static void clear_log(Face *s) {
    s->hist_n = s->hist_next = s->scroll_back = 0;
    s->q.head = s->q.tail; s->typing = 0; s->vox_hm[0] = 0;
    render(s);
}
static void check_helmet_hold(Face *s, u32 now) {
    if (!s->helmet_held || now - s->helmet_press_t < HELMET_HOLD_MS) return;
    s->helmet_held = s->helmet_taps = 0;
    s->theme = (u8)((s->theme + 1) % THEMES);
    settings_save(s);
    apply_theme(s); place_clock(s); style_tabs(s); render(s);
}
static void on_helmet(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e);
    switch (lv_event_get_code(e)) {
    case EV_PRESSED: s->helmet_press_t = lv_tick_get(); s->helmet_held = 1; break;
    case EV_RELEASED: {
        u32 now = lv_tick_get();
        if (s->helmet_held && now - s->helmet_press_t <= TAP_GAP_MS) {
            if (now - s->helmet_tap_t > TAP_GAP_MS) s->helmet_taps = 0;
            s->helmet_tap_t = now;
            if (++s->helmet_taps == 3) { s->helmet_taps = 0; clear_log(s); }
        } else s->helmet_taps = 0;
        check_helmet_hold(s, now); /* release between two face ticks */
        s->helmet_held = 0;
        break;
    }
    case EV_PRESS_LOST:
    case EV_GESTURE: s->helmet_held = s->helmet_taps = 0; break;
    }
}
static void on_tab(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e); lv_obj_t *o = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    for (u8 i = 0; i < 3; i++) if (s->tab[i] == o && s->mode != i) { s->mode = i; s->now = lv_tick_get(); motor_once(1, 1); style_tabs(s); render(s); }
}
static void on_key(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e); lv_obj_t *o = lv_event_get_target(e); u32 code = lv_event_get_code(e);
    if (code != EV_CLICKED && code != EV_LONG_PRESSED) return;
    int k = o == s->key[1]; s->now = lv_tick_get();
    if (code == EV_LONG_PRESSED && !k) return;
    motor_once(1, 1);
    if (s->mode == 1) {
        if (!k) { if (s->ch_run) { s->ch_ms += s->now - s->ch_ref; s->ch_run = 0; } else { s->ch_ref = s->now; s->ch_run = 1; } }
        else { s->ch_run = 0; s->ch_ms = 0; if (code == EV_CLICKED) s->ch_preset = (u8)((s->ch_preset + 1) % 6); }
    } else if (s->mode == 2) {
        if (!k) s->tally++; else s->tally = (code == EV_LONG_PRESSED || !s->tally) ? 0 : s->tally - 1;
        s->dirty = 1; s->dirty_t = s->now;
    }
    style_tabs(s); render(s);
}
static void on_clock(lv_event_t *e) {                                           /* tap the time: 12 h <-> 24 h */
    Face *s = (Face *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    s->clock12 ^= 1; s->now = lv_tick_get(); motor_once(1, 1); settings_save(s); place_clock(s); render(s);
}
/* ================= clock tick ================= */
static void tick(lv_timer_t *tm) {
    Face *s = (Face *)timer_user_data(tm);
    s->now = lv_tick_get();
    check_helmet_hold(s, s->now);
    if (s->keep_on) wm_touch_keepalive();
    if (s->ch_run && PRESET_MIN[s->ch_preset] && s->ch_ms + (s->now - s->ch_ref) >= (u32)PRESET_MIN[s->ch_preset] * 60000u) {
        s->ch_run = 0; s->ch_ms = 0; motor_once(4, 1); tx_wrap(&s->q, "[CHRONO] TIME UP!", 1); style_tabs(s);
    }
    if (!s->typing && s->q.head != s->q.tail) {
        mcopy(&s->cur, &s->q.q[s->q.head++ % TX_QUEUE], sizeof(Line));
        s->cur_len = 0; s->typing = 1;
    } else if (s->typing) {
        u8 c = (u8)s->cur.t[s->cur_len];
        if (c) s->cur_len += tx_len(c);
        else {
            mcopy(&s->hist[s->hist_next], &s->cur, sizeof(Line));
            s->hist_next = (s->hist_next + 1) % LOG_HISTORY;
            if (s->hist_n < LOG_HISTORY) s->hist_n++;
            if (s->scroll_back && s->scroll_back < scroll_limit(s)) s->scroll_back++;
            s->typing = 0;
        }
    }
    if (s->now - s->last_scan >= SCAN_MS) scan_notices(s, 1);
    anim_step(s);
    if (s->dirty && s->now - s->dirty_t > 3000) settings_save(s);
    render(s);
}

/* ================= interface for fit3/fw/home.c ================= */
static lv_obj_t *frame_box(lv_obj_t *r, i32 x, i32 y, i32 w, i32 h, u16 border, i32 bw) {
    lv_obj_t *o = mk_box(r, x, y, w, h, 0, C_BLACK); set_border_width(o, bw); set_border_color(o, border); return o;
}
static Face *face_create(lv_obj_t *root) {
    Face *s = (Face *)app_malloc(sizeof(Face)); if (!s) return 0;
    fill8(s, 0, sizeof(Face));
    s->rec = (u8 *)app_malloc(NOTICE_REC_SIZE);
    hg_open(&s->hg);
    s->now = lv_tick_get(); settings_load(s);
    const void *F_CLOCK2 = pf_init(&s->f_clock2, &PF_CLOCK, 2, 0, 0), *F_PCT = pf_init(&s->f_pct, &PF_CLOCK, 1, 0, 0), *F_SMALL2 = pf_init(&s->f_small2, &PF_SMALL, 2, 0, 1);
    const void *F_LABEL = pf_init(&s->f_label, &PF_LABEL, 1, 0, 1), *F_TAB = pf_init(&s->f_tab, &PF_TAB, 1, 0, 0), *F_LOG = pf_init(&s->f_log, &PF_LOG, 1, 1, 0);
    s->f_log.hg = &s->hg;

    set_bg_color(root, PAPER); set_bg_opa(root, 255);
    s->head = mk_text(root, 14, 15, 170, F_TAB, WHITE_INK, ALIGN_LEFT, "");
    s->plate = lv_img_create(root); lv_obj_set_pos(s->plate, 0, 0);
    lv_obj_clear_flag(s->plate, FL_CLICKABLE);
    s->helm = lv_img_create(root);
    lv_obj_add_flag(s->helm, FL_CLICKABLE);
    lv_obj_clear_flag(s->helm, FL_PRESS_LOCK | FL_SCROLLABLE);
    lv_obj_add_event_cb(s->helm, on_helmet, 0, s);
    s->date = mk_text(root, 0, 0, 162, F_SMALL2, MUTED, ALIGN_LEFT, "");
    s->clock = mk_text(root, 0, 0, 8*PF_CLOCK.w*2+1, F_CLOCK2, WHITE_INK, ALIGN_LEFT, "");
    s->ampm = mk_text(root, 0, 0, 20, F_LABEL, WHITE_INK, ALIGN_LEFT, "");
    lv_obj_add_flag(s->clock, FL_CLICKABLE); lv_obj_add_event_cb(s->clock, on_clock, 0, s);
    lv_obj_add_flag(s->ampm, FL_CLICKABLE); lv_obj_add_event_cb(s->ampm, on_clock, 0, s);
    s->battery = frame_box(root, 0, 0, 20, 10, WHITE_INK, 1);
    s->bat_fill = mk_box(s->battery, 1, 1, 1, 6, 0, WHITE_INK);
    s->pct = mk_text(root, 0, 0, 49, F_PCT, WHITE_INK, ALIGN_LEFT, "");
    s->steps = mk_text(root, 15, 266, 226, F_LABEL, WHITE_INK, ALIGN_RIGHT, "");
    s->rule = mk_box(root, 14, 283, 228, 1, 0, WHITE_INK);
    s->logtitle = mk_text(root, 15, 287, 80, F_LABEL, WHITE_INK, ALIGN_LEFT, "VOX");
    s->voxhdr = mk_text(root, 143, 287, 98, F_LABEL, MUTED, ALIGN_RIGHT, "");
    for (int r=0; r<ROWS; r++) s->row[r] = mk_text(root, 15, 302+13*r, 228, F_LOG, WHITE_INK, ALIGN_LEFT, "");
    s->big = mk_text(root, 8, 287, 116, F_CLOCK2, 0xffff, ALIGN_CENTER, "");
    s->sub = mk_text(root, 8, 322, 116, F_LABEL, 0xffff, ALIGN_CENTER, "");
    for (int i = 0; i < 2; i++) {
        s->key[i] = frame_box(root, 129 + 58 * i, 296, 54, 42, C_BRASS, 1); set_bg_color(s->key[i], C_KEYBG);
        s->key_lab[i] = mk_text(s->key[i], 0, 12, 54, F_TAB, 0xffff, ALIGN_CENTER, "");
        lv_obj_add_event_cb(s->key[i], on_key, 0, s);
    }
    static const char *const TABS[3] = { "VOX", "CHRONO", "TALLY" };
    for (int i = 0; i < 3; i++) {
        s->tab[i] = frame_box(root, 13 + 77 * i, 362, 72, 29, C_BRASSD, 1); set_bg_color(s->tab[i], C_KEYBG);
        s->tab_lab[i] = mk_text(s->tab[i], 0, 5, 72, F_TAB, 0xffff, ALIGN_CENTER, TABS[i]);
        lv_obj_add_event_cb(s->tab[i], on_tab, 0, s);
    }
    s->fx = lv_img_create(root); lv_obj_set_pos(s->fx, 0, 0); show(s->fx, 0);   /* last: on top of everything */

    apply_theme(s); place_clock(s); style_tabs(s);
    scan_notices(s, 0);
    if (s->now < FX_BOOT_UNTIL) fx_start(s, 'b', FX_BOOT, FX_BOOT_MS);
    s->spin_t = s->now;
    s->status_t = s->now - STATUS_MS;
    s->spin_timer = lv_timer_create(spin_tick, SPIN_MS, s);
    wm_set_screen_off_disabled(s->keep_on);
    s->timer = lv_timer_create(tick, TICK_MS, s);
    render(s);
    return s;
}
/* the face is shown (on) or hidden / the screen goes off (off): the timer runs only while it is seen */
static void face_run(Face *s, int on) {
    if (!s || !s->timer) return;
    if (on) { s->now = lv_tick_get(); s->spin_t = s->now; lv_timer_resume(s->timer); if (s->spin_timer) lv_timer_resume(s->spin_timer); wm_set_screen_off_disabled(s->keep_on); }
    else { s->helmet_held = s->helmet_taps = 0; lv_timer_pause(s->timer); if (s->spin_timer) lv_timer_pause(s->spin_timer); if (s->dirty) settings_save(s); wm_set_screen_off_disabled(0); }
}
/* the face comes back to the screen: the RITES menu may have changed the settings; refresh the status values */
static void face_enter(Face *s) {
    if (!s) return;
    u8 th = s->theme; settings_load(s);
    s->now = lv_tick_get();
    if (th != s->theme) { apply_theme(s); style_tabs(s); }
    scan_notices(s, 1);
    place_clock(s); s->status_t = s->now - STATUS_MS; render(s);
}
static void face_destroy(Face *s) {
    if (!s) return;
    wm_set_screen_off_disabled(0);
    if (s->spin_timer) lv_timer_del(s->spin_timer);
    if (s->timer) lv_timer_del(s->timer);
    if (s->dirty) settings_save(s);
    while (s->groups) { NoticeGroup *next = s->groups->next; app_free(s->groups); s->groups = next; }
    if (s->rec) app_free(s->rec);
    hg_close(&s->hg);
    app_free(s);
}
