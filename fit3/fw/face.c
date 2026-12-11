/* SPDX-License-Identifier: GPL-3.0-or-later */
/* face.c: the watch face of the firmware mode (window 0x02, created by fit3/fw/home.c), an Inquisitorial dossier for one of six Space Marine chapter themes.
 *
 *   +++ CHAPTER +++                        [helmet]   the chapter helmet (64 x 74, 16 frames, scripts/gen_fit3_helmet.py) turns once when the screen comes on,
 *   2026. 12. 11 | Dec. 11. 2026                      a notification arrives or it is tapped
 *   21:15:30 (tap: 12 h / 24 h)
 *   CHRONO-RITE 24H
 *   [skull][battery gauge] 87%
 *   ----------------------------------------------
 *   +++ VOX-CAST 09:14 +++                            VOX: the notification log (Hangul and Latin, wrapped by fit3/fw/text.h; hold it to clear)
 *   4 log rows                                        CHRONO: stopwatch / countdown; TALLY: a counter
 *   [ VOX ] [ CHRONO ] [ TALLY ]
 *
 * Every text uses the pixel fonts of fit3/fw/fonts.h (JetBrains Mono; Hangul from Fusion Pixel 12px Monospaced KR), some doubled, through an lv_font_t of our
 * own (PixFont). Colours come in four brightness steps per chapter (ACC: what just arrived; FG: the clock, older notifications; MID: calm labels; DIM: quiet).
 * Settings (chapter, 12 h clock, screen kept on) are in /user/dw_face.sav; the RITES menu (fit3/fw/home.c) changes them and the face reads them when shown.
 * Full-screen CRT animations (scripts/gen_fit3_fx.py) play at boot and when a notification arrives. Freestanding: no libc, no .data/.bss. */
#include "fonts.h"
#include "text.h"

/* ---- firmware functions not in ui.h (R390XXU0AZA3 only; fit3/README.md) ---- */
#define fetch_notice(buf, group, index, count) F(0x2c0ed1f8, void, (void *, u32, u32, u32, void *))(buf, 1, group, index, count)
#define set_border_color(o, c)                 F(0x2c27d584, void, (lv_obj_t *, u16, u32))(o, c, 0)
#define wm_touch_keepalive()                   F(0x2c224f2c, void, (void))()
#define wm_set_screen_off_disabled(v)          F(0x2c224d60, void, (u32))(v)
#define rtc_get_time(out)                      F(0x2c0cb8f4, void, (i32 *))(out)   /* [1] s, [2] min, [3] h, [4] day, [5] month, [6] year, [7] weekday (0x2c0cc040 logs them) */
#define battery_percent_get()                  F(0x2c0eacd8, u32, (void))()
#define lv_timer_pause(t)                      F(0x2c28a61c, void, (lv_timer_t *))(t)
#define lv_timer_resume(t)                     F(0x2c28a626, void, (lv_timer_t *))(t)
#define SYS_LANG (*(volatile u8 *)0x200fafe0)                                   /* index into the 69 language packs (0x2c30d1ec): 28 = language_ko.res */
#define LANG_KO 28

#define NOTICE_REC_SIZE 0x600
#define NOTICE_SEQ 0x124
#define NOTICE_TITLE 0x1b8
#define NOTICE_TEXT 0x25a
#define NOTICE_GROUPS 32
#define SEEN 16
#define TICK_MS 50
#define BUZZ_GAP_MS 160
#define SCAN_MS 5000
#define ROWS 4
#define SAVE_PATH "/user/dw_face.sav"
#define SAVE_MAGIC 0x33465744u                                                  /* "DWF3" */

/* ---- chapters ---- */
#define THEMES 6
static const char *const CH_NAME[THEMES] = { "ULTRAMARINES", "BLOOD ANGELS", "DARK ANGELS", "IMPERIAL FISTS", "WHITE SCARS", "DEATHWATCH" };
static const u16 C_ACC[THEMES]  = { 0xd73f, 0xfeb9, 0xdf9a, 0xff99, 0xffdd, 0xf79e };   /* pale: what just arrived */
static const u16 C_FG[THEMES]   = { 0x857e, 0xf40e, 0x8e4f, 0xf68b, 0xe6f9, 0xc65a };   /* bright: the clock, older notifications */
static const u16 C_MID[THEMES]  = { 0x5bf7, 0xc30b, 0x5c8a, 0xbd08, 0xacf1, 0x8c93 };   /* calm: labels, tabs, system lines */
static const u16 C_DIM[THEMES]  = { 0x328f, 0x9289, 0x3b06, 0x8366, 0x6b2b, 0x5b0d };   /* quiet: older system lines, headers of the log */
static const u16 C_HEAD[THEMES] = { 0xe60f, 0xe60f, 0xe6b5, 0xe288, 0xe206, 0xe206 };   /* the chapter title */
static const u16 C_RULE[THEMES] = { 0xb449, 0x98e3, 0x3b06, 0x8366, 0x98e3, 0x8c93 };   /* the divider */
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
#define SPIN_FRAMES 16
#define SPIN_MS 60

static const u8 PRESET_MIN[6] = { 0, 1, 3, 5, 10, 25 };
static const char *const MONTHS[12] = { "Jan.", "Feb.", "Mar.", "Apr.", "May", "Jun.", "Jul.", "Aug.", "Sep.", "Oct.", "Nov.", "Dec." };

/* a 10 x 10 skull for the battery gauge (lv_img_dsc_t: cf 5 = LV_IMG_CF_TRUE_COLOR_ALPHA, RGB565 little endian + alpha, like the toolkit's own app-list icon) */
static const u8 SKULL_PX[300] = {
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00,
    0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff,
    0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff,
    0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff,
    0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff,
    0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
    0x00, 0x00, 0x00, 0x00, 0x00, 0x00, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x49, 0xb4, 0xff, 0x00, 0x00, 0x00, 0x00, 0x00, 0x00,
};
typedef struct { u32 header, size; const void *data; } ImgDsc;
static const ImgDsc SKULL_IMG = { 5u | 10u << 10 | 10u << 21, sizeof SKULL_PX, SKULL_PX };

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
typedef struct { VFont f; const PFont *pf; u8 scale, hangul, pad[2]; u8 bmp[PF_BMP]; } PixFont;

/* the 11 rows of a Hangul syllable or jamo from the two-half table of fonts.h (scripts/gen_fit3_hangul.py decode() is the same) */
static int hg_rows(u32 cp, u16 *r) {
    const u8 *top, *bot;
    if (cp - 0xac00u < 11172u) {
        u32 s = cp - 0xac00u, lv = s / 28u, v = lv % 21u, b = HG_SYL[s];
        top = HG_TOP[HG_LV_TOP[HG_LV_START[lv] + (b & 7u)]];
        bot = HG_BOT[HG_VT_BOT[HG_VT_START[v * 28u + s % 28u] + (b >> 3)]];
    } else if (cp - 0x3131u < 51u) {
        top = HG_JAMO[cp - 0x3131u]; bot = top + HG_TOP_ROWS;
    } else return 0;
    for (u32 i = 0; i < HG_TOP_ROWS; i++) r[i] = HG_ROWS[top[i]];
    for (u32 i = HG_TOP_ROWS; i < HG_GLYPH_ROWS; i++) r[i] = HG_ROWS[bot[i - HG_TOP_ROWS]];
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
    if (p->hangul && tx_hangul(letter)) {                                       /* 12 x 11 dots; the baseline is above the last two rows */
        g->adv_w = (u16)(12 * s); g->box_w = (u16)(12 * s); g->box_h = (u16)(11 * s); g->ofs_x = 0; g->ofs_y = (short)(-2 * (i32)s);
    } else {
        const PFont *pf = p->pf;
        g->adv_w = (u16)(pf->w * s); g->box_w = (u16)(pf->w * s); g->box_h = (u16)(pf->h * s); g->ofs_x = 0; g->ofs_y = (short)(-(i32)(pf->h - pf->base) * (i32)s);
    }
    g->flags = (u8)((g->flags & ~31u) | 1u);                                    /* 1 bpp, not a placeholder */
    return 1;
}
static const u8 *pf_bitmap(const VFont *f, u32 letter) {
    PixFont *p = (PixFont *)f; u32 s = p->scale, w, h; u16 rows[16];
    if (p->hangul && hg_rows(letter, rows)) { w = 12; h = 11; }
    else {
        const PFont *pf = p->pf; const u8 *b = pf->bits + (u32)pf_index(pf, letter) * pf->h * pf->bpr; w = pf->w; h = pf->h;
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
static const void *pf_init(PixFont *p, const PFont *pf, u32 scale, int hangul) {
    fill8(p, 0, sizeof *p); p->pf = pf; p->scale = (u8)scale; p->hangul = (u8)hangul;
    i32 asc = pf->base, desc = pf->h - pf->base;
    if (hangul) { if (asc < 9) asc = 9; if (desc < 2) desc = 2; }
    p->f.glyph = pf_glyph; p->f.bitmap = pf_bitmap;
    p->f.line_height = (asc + desc) * (i32)scale; p->f.base_line = desc * (i32)scale;
    return &p->f;
}

/* ================= state ================= */
typedef struct { u32 magic; u8 theme, clock12, keep_on, pad; u32 tally; } SaveFile;
typedef struct {
    u32 magic;
    u8 theme, clock12, keep_on, mode;                                           /* mode 0 VOX, 1 CHRONO, 2 TALLY */
    u32 tally;
    Line hist[ROWS - 1]; u32 hist_n; LineQ q; Line cur; u32 cur_len; u8 typing, ch_run, ch_preset, dirty;
    u32 ch_ms, ch_ref, now, last_buzz, last_scan, dirty_t;
    u32 seen[SEEN], seen_n; u8 *rec;
    char tmp[128], vox_hm[6];
    lv_obj_t *head, *helm, *date, *clock, *sec, *ampm, *rite, *bat_fill, *pct, *rule, *voxhdr, *row[ROWS], *logpad;
    lv_obj_t *tab[3], *tab_lab[3], *big, *sub, *key[2], *key_lab[2], *fx;
    lv_timer_t *timer;
    u8 fx_kind, fx_i, fx_n, spin_i; u32 fx_t, fx_ms, spin_t; u8 spinning, pad2[3];
    char c_date[20], c_clock[8], c_sec[6], c_ampm[4], c_pct[6], c_vox[32], c_rite[20], c_row[ROWS][TX_LINE_BYTES + 2], c_big[10], c_sub[24];
    PixFont f_clock2, f_pct, f_small2, f_label, f_tab, f_log;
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
static void buzz(Face *s, u32 id) { motor_once(id, 1); s->last_buzz = s->now; }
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
    char p[48], *b = put(p, IMG_DIR); *b++ = (char)kind; *b++ = (char)('0' + theme); b = put2(b, i); put(b, ".bin");
    lv_img_set_src(o, p);                                                       /* LVGL copies a file path; a missing file draws nothing */
}
static void fx_start(Face *s, u8 kind, u32 frames, u32 ms) {
    s->fx_kind = kind; s->fx_n = (u8)frames; s->fx_i = 0; s->fx_ms = ms; s->fx_t = s->now;
    img_file(s->fx, kind, s->theme, 0); show(s->fx, 1);
}
static void spin_start(Face *s) { s->spinning = 1; s->spin_i = 0; s->spin_t = s->now; }
static void anim_step(Face *s) {
    if (s->fx_n && s->now - s->fx_t >= s->fx_ms) {
        s->fx_t = s->now;
        if (++s->fx_i < s->fx_n) img_file(s->fx, s->fx_kind, s->theme, s->fx_i); else { s->fx_n = 0; show(s->fx, 0); }
    }
    if (s->spinning && s->now - s->spin_t >= SPIN_MS) {
        s->spin_t = s->now; s->spin_i = (u8)((s->spin_i + 1) % SPIN_FRAMES);
        img_file(s->helm, 'h', s->theme, s->spin_i);
        if (!s->spin_i) s->spinning = 0;                                        /* one turn, back to the front */
    }
}

/* ---- notifications ---- */
static void scan_notices(Face *s, int announce) {
    if (!s->rec) return;
    for (u32 g = 0; g < NOTICE_GROUPS; g++) {
        u32 count = 0;
        fetch_notice(s->rec, g, 0, &count); count &= 0xff;
        if (!count) continue;
        if (count > 1) { u32 c2 = 0; fetch_notice(s->rec, g, count - 1, &c2); }
        u32 seq = *(u32 *)(s->rec + NOTICE_SEQ);
        u32 i = 0; while (i < SEEN && i < s->seen_n && s->seen[i] != seq) i++;
        if (i < SEEN && i < s->seen_n) continue;
        s->seen[s->seen_n++ % SEEN] = seq; if (s->seen_n >= 2 * SEEN) s->seen_n -= SEEN;
        if (!announce) continue;
        char *b = tx_convert(s->tmp, s->rec + NOTICE_TITLE, 0xa2, 40, 15 * TX_CW_ASCII);
        for (char *q = s->tmp; q < b; q++) if (*q == '\n') *q = ' ';
        *b++ = ':'; *b++ = ' ';
        tx_convert(b, s->rec + NOTICE_TEXT, 0x222, (u32)(s->tmp + sizeof s->tmp - b), TX_QUEUE * TX_LINE_W);
        tx_wrap(&s->q, s->tmp, 1);
        i32 rt[12]; fill8(rt, 0, sizeof rt); rtc_get_time(rt);
        put2(put(put2(s->vox_hm, (u32)rt[3]), ":"), (u32)rt[2]);
        fx_start(s, 'n', FX_NOTE, FX_NOTE_MS); spin_start(s);
    }
}

/* ================= drawing ================= */
static void apply_theme(Face *s) {
    u32 t = s->theme; char b[40], *p;
    p = put(b, "+++ "); p = put(p, CH_NAME[t]); put(p, " +++"); lv_label_set_text(s->head, b);
    set_text_color(s->head, C_HEAD[t]); set_text_color(s->date, C_MID[t]); set_text_color(s->clock, C_FG[t]); set_text_color(s->sec, C_MID[t]);
    set_text_color(s->ampm, C_MID[t]); set_text_color(s->pct, C_FG[t]); set_bg_color(s->bat_fill, C_FG[t]); set_bg_color(s->rule, C_RULE[t]);
    set_text_color(s->voxhdr, C_DIM[t]); set_text_color(s->big, C_FG[t]); set_text_color(s->sub, C_MID[t]);
    for (int i = 0; i < 2; i++) set_text_color(s->key_lab[i], C_FG[t]);
    img_file(s->helm, 'h', t, s->spinning ? s->spin_i : 0);
}
static void style_tabs(Face *s) {
    u32 t = s->theme;
    for (int i = 0; i < 3; i++) {
        int a = i == s->mode;
        set_border_width(s->tab[i], a ? 2 : 1); set_border_color(s->tab[i], a ? C_BRASS : C_BRASSD);
        set_text_color(s->tab_lab[i], a ? C_ACC[t] : C_MID[t]);
    }
    int vox = s->mode == 0;
    show(s->voxhdr, vox); show(s->logpad, vox);
    for (int r = 0; r < ROWS; r++) show(s->row[r], vox);
    show(s->big, !vox); show(s->sub, !vox); show(s->key[0], !vox); show(s->key[1], !vox);
    if (s->mode == 1) { lv_label_set_text(s->key_lab[0], s->ch_run ? "STOP" : "GO"); lv_label_set_text(s->key_lab[1], "SET"); }
    if (s->mode == 2) { lv_label_set_text(s->key_lab[0], "+1"); lv_label_set_text(s->key_lab[1], "-1"); }
}
static void render(Face *s) {
    u32 t = s->theme; char b[40], *p;
    i32 rt[12]; fill8(rt, 0, sizeof rt); rtc_get_time(rt);
    u32 h = (u32)rt[3], mi = (u32)rt[2], se = (u32)rt[1], d = (u32)rt[4], mo = (u32)rt[5], y = (u32)rt[6];
    int ok = h < 24u && mi < 60u && se < 60u;
    if (ok && mo - 1u < 12u && d - 1u < 31u) {
        if (SYS_LANG == LANG_KO) { p = putn(b, y, 4); p = put(p, ". "); p = put2(p, mo); p = put(p, ". "); put2(p, d); }
        else { p = put(b, MONTHS[mo - 1]); p = put(p, " "); p = put2(p, d); p = put(p, ". "); putn(p, y, 4); }
    } else put(b, "----. --. --");
    TXT(s->date, s->c_date, b);
    if (ok) {
        u32 hh = s->clock12 ? (h % 12u ? h % 12u : 12u) : h;
        p = put2(b, hh); p = put(p, ":"); put2(p, mi); TXT(s->clock, s->c_clock, b);
        p = put(b, ":"); put2(p, se); TXT(s->sec, s->c_sec, b);
        TXT(s->ampm, s->c_ampm, s->clock12 ? (h < 12u ? "AM" : "PM") : "");
    } else { TXT(s->clock, s->c_clock, "--:--"); TXT(s->sec, s->c_sec, ":--"); }
    TXT(s->rite, s->c_rite, s->clock12 ? "CHRONO-RITE 12H" : "CHRONO-RITE 24H");

    u32 bat = battery_percent_get(); if (bat > 100u) bat = 0;
    lv_obj_set_size(s->bat_fill, (i32)(126u * bat / 100u), 8);
    p = putn(b, bat, 1); put(p, "%"); TXT(s->pct, s->c_pct, b);

    if (s->mode == 0) {
        p = put(b, "+++ VOX-CAST "); p = put(p, s->vox_hm[0] ? s->vox_hm : "--:--"); put(p, " +++"); TXT(s->voxhdr, s->c_vox, b);
        for (u32 r = 0; r < ROWS; r++) {
            lv_obj_t *lab = s->row[r];
            if (r < ROWS - 1) {
                i32 idx = (i32)s->hist_n - (i32)(ROWS - 1) + (i32)r;
                if (idx < 0) { TXT(lab, s->c_row[r], ""); continue; }
                const Line *l = &s->hist[(u32)idx % (ROWS - 1)];
                int old = r + 2 < ROWS;                                        /* not the newest history line: one step quieter */
                TXT(lab, s->c_row[r], l->t); set_text_color(lab, l->accent ? (old ? C_FG[t] : C_ACC[t]) : (old ? C_DIM[t] : C_MID[t]));
            } else if (s->typing) {
                char lb[TX_LINE_BYTES + 2]; mcopy(lb, s->cur.t, s->cur_len); lb[s->cur_len] = '_'; lb[s->cur_len + 1] = 0;
                TXT(lab, s->c_row[r], lb); set_text_color(lab, s->cur.accent ? C_ACC[t] : C_MID[t]);
            } else { TXT(lab, s->c_row[r], ((s->now / 500) & 1) ? "> _" : "> "); set_text_color(lab, C_MID[t]); }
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
static void on_tab(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e); lv_obj_t *o = lv_event_get_target(e);
    if (lv_event_get_code(e) != EV_CLICKED) return;
    for (u8 i = 0; i < 3; i++) if (s->tab[i] == o && s->mode != i) { s->mode = i; s->now = lv_tick_get(); buzz(s, 1); style_tabs(s); render(s); }
}
static void on_key(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e); lv_obj_t *o = lv_event_get_target(e); u32 code = lv_event_get_code(e);
    if (code != EV_CLICKED && code != EV_LONG_PRESSED) return;
    int k = o == s->key[1]; s->now = lv_tick_get();
    if (code == EV_LONG_PRESSED && !k) return;
    buzz(s, 1);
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
    s->clock12 ^= 1; s->now = lv_tick_get(); buzz(s, 1); settings_save(s); render(s);
}
static void on_helm(lv_event_t *e) {
    Face *s = (Face *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) == EV_CLICKED && !s->spinning) { s->now = lv_tick_get(); spin_start(s); }
}
static void on_log(lv_event_t *e) {                                             /* hold the log: clear it */
    Face *s = (Face *)lv_event_get_user_data(e);
    if (lv_event_get_code(e) != EV_LONG_PRESSED) return;
    s->now = lv_tick_get(); buzz(s, 4); s->hist_n = 0; s->q.head = s->q.tail; s->typing = 0; render(s);
}

/* ================= clock tick ================= */
static void tick(lv_timer_t *tm) {
    Face *s = (Face *)timer_user_data(tm);
    s->now = lv_tick_get();
    if (s->keep_on) wm_touch_keepalive();
    if (s->ch_run && PRESET_MIN[s->ch_preset] && s->ch_ms + (s->now - s->ch_ref) >= (u32)PRESET_MIN[s->ch_preset] * 60000u) {
        s->ch_run = 0; s->ch_ms = 0; buzz(s, 4); tx_wrap(&s->q, "[CHRONO] TIME UP!", 1); style_tabs(s);
    }
    if (!s->typing && s->q.head != s->q.tail) {
        mcopy(&s->cur, &s->q.q[s->q.head++ % TX_QUEUE], sizeof(Line));
        s->cur_len = 0; s->typing = 1;
        if (s->cur.accent) buzz(s, 4);
    } else if (s->typing) {
        u8 c = (u8)s->cur.t[s->cur_len];
        if (c) { s->cur_len += tx_len(c); if (c != ' ' && s->now - s->last_buzz >= BUZZ_GAP_MS) buzz(s, 1); }
        else { mcopy(&s->hist[s->hist_n++ % (ROWS - 1)], &s->cur, sizeof(Line)); s->typing = 0; }
    }
    if (s->now - s->last_scan >= SCAN_MS) { s->last_scan = s->now; scan_notices(s, 1); }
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
    s->now = lv_tick_get(); settings_load(s);
    const void *F_CLOCK2 = pf_init(&s->f_clock2, &PF_CLOCK, 2, 0), *F_PCT = pf_init(&s->f_pct, &PF_CLOCK, 1, 0), *F_SMALL2 = pf_init(&s->f_small2, &PF_SMALL, 2, 0);
    const void *F_LABEL = pf_init(&s->f_label, &PF_LABEL, 1, 0), *F_TAB = pf_init(&s->f_tab, &PF_TAB, 1, 0), *F_LOG = pf_init(&s->f_log, &PF_LOG, 2, 1);

    set_bg_color(root, C_BLACK); set_bg_opa(root, 255);
    lv_obj_t *fr = frame_box(root, 3, 3, SCREEN_W - 6, SCREEN_H - 6, C_BRASSD, 2); set_bg_opa(fr, 0);
    static const short CX[4] = { 0, SCREEN_W - 8, 0, SCREEN_W - 8 }, CY[4] = { 0, 0, SCREEN_H - 8, SCREEN_H - 8 };
    for (int i = 0; i < 4; i++) mk_box(root, CX[i], CY[i], 8, 8, 0, C_BRASS);
    s->head = mk_text(root, 12, 8, 180, F_LABEL, 0xffff, ALIGN_LEFT, "");
    s->helm = lv_img_create(root); lv_obj_set_pos(s->helm, SCREEN_W - 70, 10); lv_obj_add_flag(s->helm, FL_CLICKABLE);
    lv_obj_add_event_cb(s->helm, on_helm, 0, s);
    s->date = mk_text(root, 10, 28, 184, F_SMALL2, 0xffff, ALIGN_LEFT, "");     /* "Dec. 11. 2026": 13 x 14 px */
    s->clock = mk_text(root, 12, 52, 112, F_CLOCK2, 0xffff, ALIGN_LEFT, "");
    lv_obj_add_flag(s->clock, FL_CLICKABLE); lv_obj_add_event_cb(s->clock, on_clock, 0, s);
    s->sec = mk_text(root, 126, 62, 44, F_SMALL2, 0xffff, ALIGN_LEFT, "");
    s->ampm = mk_text(root, 172, 70, 24, F_LABEL, 0xffff, ALIGN_LEFT, "");
    s->rite = mk_text(root, 14, 98, 160, F_LABEL, C_BRASS, ALIGN_LEFT, "");
    lv_obj_t *sk = lv_img_create(root); lv_obj_set_pos(sk, 14, 119); lv_img_set_src(sk, &SKULL_IMG);
    lv_obj_t *bb = frame_box(root, 28, 118, 130, 12, C_BRASS, 1); (void)bb;
    s->bat_fill = mk_box(root, 30, 120, 1, 8, 0, 0xffff);
    s->pct = mk_text(root, 166, 114, 70, F_PCT, 0xffff, ALIGN_LEFT, "");
    s->rule = mk_box(root, 10, 142, SCREEN_W - 20, 4, 0, 0xffff);
    s->voxhdr = mk_text(root, 16, 152, 228, F_LABEL, 0xffff, ALIGN_LEFT, "");
    for (int r = 0; r < ROWS; r++) s->row[r] = mk_text(root, 16, 174 + 32 * r, 230, F_LOG, 0xffff, ALIGN_LEFT, "");
    s->logpad = mk_box(root, 10, 150, SCREEN_W - 20, 196, 0, C_BLACK); set_bg_opa(s->logpad, 0);
    lv_obj_add_flag(s->logpad, FL_CLICKABLE); lv_obj_add_event_cb(s->logpad, on_log, 0, s);
    s->big = mk_text(root, 0, 186, SCREEN_W, F_CLOCK2, 0xffff, ALIGN_CENTER, "");
    s->sub = mk_text(root, 0, 236, SCREEN_W, F_LABEL, 0xffff, ALIGN_CENTER, "");
    for (int i = 0; i < 2; i++) {
        s->key[i] = frame_box(root, 20 + 116 * i, 274, 100, 48, C_BRASS, 1); set_bg_color(s->key[i], C_KEYBG);
        s->key_lab[i] = mk_text(s->key[i], 0, 15, 100, F_TAB, 0xffff, ALIGN_CENTER, "");
        lv_obj_add_event_cb(s->key[i], on_key, 0, s);
    }
    static const char *const TABS[3] = { "VOX", "CHRONO", "TALLY" };
    for (int i = 0; i < 3; i++) {
        s->tab[i] = frame_box(root, 6 + 82 * i, SCREEN_H - 50, 78, 40, C_BRASSD, 1); set_bg_color(s->tab[i], C_KEYBG);
        s->tab_lab[i] = mk_text(s->tab[i], 0, 11, 78, F_TAB, 0xffff, ALIGN_CENTER, TABS[i]);
        lv_obj_add_event_cb(s->tab[i], on_tab, 0, s);
    }
    s->fx = lv_img_create(root); lv_obj_set_pos(s->fx, 0, 0); show(s->fx, 0);   /* last: on top of everything */

    apply_theme(s); style_tabs(s);
    tx_wrap(&s->q, "VOX LINK UP", 0);
    scan_notices(s, 0); s->last_scan = s->now;
    if (s->now < FX_BOOT_UNTIL) fx_start(s, 'b', FX_BOOT, FX_BOOT_MS);
    spin_start(s);
    wm_set_screen_off_disabled(s->keep_on);
    s->timer = lv_timer_create(tick, TICK_MS, s);
    render(s);
    return s;
}
/* the face is shown (on) or hidden / the screen goes off (off): the timer runs only while it is seen */
static void face_run(Face *s, int on) {
    if (!s || !s->timer) return;
    if (on) { s->now = lv_tick_get(); lv_timer_resume(s->timer); wm_set_screen_off_disabled(s->keep_on); }
    else { lv_timer_pause(s->timer); wm_set_screen_off_disabled(0); }
}
/* the face comes back to the screen: the RITES menu may have changed the settings; the helmet turns once */
static void face_enter(Face *s) {
    if (!s) return;
    u8 th = s->theme; settings_load(s);
    s->now = lv_tick_get();
    if (th != s->theme) { apply_theme(s); style_tabs(s); }
    spin_start(s); render(s);
}
static void face_destroy(Face *s) {
    if (!s) return;
    wm_set_screen_off_disabled(0);
    if (s->timer) lv_timer_del(s->timer);
    if (s->dirty) settings_save(s);
    if (s->rec) app_free(s->rec);
    app_free(s);
}
