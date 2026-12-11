/* SPDX-License-Identifier: GPL-3.0-or-later */
/* vox.c: Death Watch multi-mode Cogitator & VOX Terminal for Galaxy Fit3 (SM-R390, R390XXU0AZA3).
 *
 * Kept strictly under 4 KB image+reloc (like verified tennis.f3x at 3928 B) so app_malloc always succeeds.
 * Modes (cycle via key 0):
 *   0 VOX    : HH:MM:SS watchface + PWR/STP/HR telemetry (battery, today's steps, current or last heart rate) + 4-line live VOX terminal + notifications + PING demo + CLR
 *   1 CHRONO : MM:SS stopwatch & countdown presets (0/1/3/5/10/25m) with completion haptic alarm
 *   2 TALLY  : persistent counter (+1 / -1 / long-press reset) saved to /user/deathwatch.sav
 * Row-2 keys: THEME (3 factions), VIB (cycle haptic patterns 1..12), ON/AUTO (keep screen awake).
 *
 * Rules of .f3x: no mutable globals, no libc, no libgcc, ASCII only.
 *
 * VOX_FW (defined by the firmware mode, fit3/fw/home.c; never in the .f3x, which has no room for it):
 *   - notifications keep Hangul (U+AC00..U+D7A3 and the compatibility jamo U+3131..U+3163) instead of '?'. The log rows get a font of their own that draws those code points
 *     from fit3/fw/hangul_font.h (Galmuri, every syllable, at twice its 12 px) and hands every other one to the Roboto font
 *   - lines are measured in columns (an ASCII character 1, a Hangul one 2, 24 px) and wrapped between words; a line break of the message starts a new line
 *   - full-screen CRT animations from image files in /nand/system/image (scripts/gen_fit3_fx.py): at boot, and when a notification arrives */
#include "ui.h"

/* ---- firmware functions not in ui.h (fit3-toolkit docs/symbols.csv & docs/details.md, R390XXU0AZA3 only) ---- */
#define fetch_notice(buf, group, index, count) F(0x2c0ed1f8, void, (void *, u32, u32, u32, void *))(buf, 1, group, index, count)
#define set_border_color(o, c)                 F(0x2c27d584, void, (lv_obj_t *, u16, u32))(o, c, 0)
#define wm_touch_keepalive()                   F(0x2c224f2c, void, (void))()
#define wm_set_screen_off_disabled(v)          F(0x2c224d60, void, (u32))(v)
#define rtc_get_time(out)                      F(0x2c0cb8f4, void, (i32 *))(out)
#define battery_percent_get()                  F(0x2c0eacd8, u32, (void))()
/* steps and heart rate (found in R390XXU0AZA3, see fit3/fw/README.md):
 *   0x2c0c8d78 today's steps = the synced daily base (0x20107df8) + the live pedometer count (read under _g_app_step_sum_mutex)
 *   0x2c0cf3d0(buf12) the last heart-rate measurement, value at +6 (the stock health page reads it; 0x2c0cf38c, the value being measured now, is left out to keep the
 *   .f3x under 4 KB: the last value follows each measurement) */
#define steps_today()                          F(0x2c0c8d78, u32, (void))()
#define hr_last(buf)                           F(0x2c0cf3d0, u32, (void *))(buf)

static __attribute__((noinline)) void w_bg(lv_obj_t *o, u16 c) { set_bg_color(o, c); }
static __attribute__((noinline)) void w_tc(lv_obj_t *o, u16 c) { set_text_color(o, c); }
static __attribute__((noinline)) void w_keep(u32 v) { wm_set_screen_off_disabled(v); }

#define NOTICE_REC_SIZE 0x600
#define NOTICE_SEQ 0x124
#define NOTICE_TITLE 0x1b8
#define NOTICE_TEXT 0x25a
#define NOTICE_GROUPS 32

#define FT_LOG ROBOTO_MEDIUM(10)                                           /* 20 px */
#define SAVE_PATH "/user/deathwatch.sav"
#define SAVE_MAGIC 0x32585644u                                             /* "DVX2" */

#define LINES 4
#define COLS 19
#define QUEUE 8
#define SEEN 16
#define TICK_MS 50
#define BUZZ_GAP_MS 160
#define SCAN_MS 5000
#define LOG_Y 128
#define ROW_H 32
#define KEY1_Y 270
#define KEY2_Y 334
#define KEY_H 52
#ifdef VOX_FW
#define FX_PATH "P:/nand/system/image/dw_"                                 /* + kind ('b' boot, 'n' notification) + theme digit + 2-digit frame + ".bin" */
#define FX_BOOT 14                                                         /* frames: = scripts/gen_fit3_fx.py FX_BOOT, FX_NOTE */
#define FX_NOTE 8
#define FX_BOOT_MS 90
#define FX_NOTE_MS 70
#define FX_BOOT_UNTIL 120000u                                              /* the boot animation plays for a watch face made this soon after boot */
#define LINE_BYTES (COLS * 3 / 2 + 2)                                      /* a Hangul character: 3 bytes, 2 columns */
#define ROW_CAP (LINE_BYTES + 2)                                           /* a row's label text: a line and the cursor */
#define TMP_BYTES 128
#else
#define LINE_BYTES (COLS + 1)
#define ROW_CAP TXT_MAX
#define TMP_BYTES 80
#endif

/* ---- faction presets (RGB565) ---- */
#define THEMES 3
static const char *const THEME_NAME[THEMES] = { "MECHANICUS", "IMPERIAL GUARD", "INQUISITION" };
static const u16 THEME_FG[THEMES] = { 0x07e8, 0xfd80, 0xf945 };           /* #00FF41, #FFB000, #FF2A2A */
static const u16 THEME_DIM[THEMES] = { 0x03c4, 0x82c0, 0x80a2 };
static const u16 THEME_ACC[THEMES] = { 0xf945, 0xef5a, 0xfd80 };
static const u16 THEME_KEY_BG[THEMES] = { 0x00c0, 0x2080, 0x2000 };

static const char *const DEMOS[4] = {
    "[VOX] DROP INBOUND",
#ifdef VOX_FW
    "[VOX] \xea\xb0\x95\xed\x95\x98 \xea\xb0\x9c\xec\x8b\x9c",                              /* "[VOX] 강하 개시" */
    "[CMD] HOLD SECTOR 7",
    "[VOX] \xed\x99\xa9\xec\xa0\x9c\xeb\xa5\xbc \xec\x9c\x84\xed\x95\x98\xec\x97\xac",  /* "[VOX] 황제를 위하여" */
#else
    "[AUSPEX] XENOS PING",
    "[CMD] HOLD SECTOR 7",
    "[VOX] EMPEROR WATCH",
#endif
};
static const u8 PRESET_MIN[6] = { 0, 1, 3, 5, 10, 25 };

#ifdef VOX_FW
/* ---- Hangul: a font that draws Hangul from fit3/fw/hangul_font.h and passes every other code point to a Roboto font ----
 * The LVGL 8.3 of R390XXU0AZA3 (LV_USE_LARGE_COORD: lv_coord_t is 32 bits). lv_font_t is 32 bytes (lv_font_load allocates 32; lv_font_get_glyph_dsc_fmt_txt reads dsc at +20);
 * lv_font_glyph_dsc_t: resolved_font +0, adv_w +4, box_w +6, box_h +8, ofs_x +10, ofs_y +12, bpp (4 bits) and is_placeholder (1 bit) in the byte at +14
 * (lv_font_get_glyph_dsc_fmt_txt 0x2c288d70 writes those). A 1 bpp bitmap is rows of dots, most significant bit first, with no padding between rows. */
#include "fw/hangul_font.h"
#define HG_SCALE 2
#define HG_W (HG_DOTS * HG_SCALE)                                          /* 24 */
#define HG_H (HG_GLYPH_ROWS * HG_SCALE)                                    /* 22 */
typedef struct VFont VFont;
typedef struct { const VFont *resolved; u16 adv_w, box_w, box_h; short ofs_x, ofs_y; u8 flags, pad; } VGlyph;
struct VFont {
    int (*glyph)(const VFont *f, VGlyph *g, u32 letter, u32 next);
    const u8 *(*bitmap)(const VFont *f, u32 letter);
    i32 line_height, base_line; u8 subpx; signed char ul_pos, ul_thick; u8 pad; const void *dsc; const VFont *fallback; void *user_data;
};
typedef struct { VFont f; const VFont *base; i32 ofs_y; u8 bmp[HG_W / 8 * HG_H]; } HFont;
#ifdef __arm__
typedef char vfont_is_32_bytes[sizeof(VFont) == 32 ? 1 : -1];             /* on the watch (the PC test of scripts/test_fit3_wrap.c has 64-bit pointers) */
#endif

/* the 11 rows of a Hangul syllable or jamo (fit3/fw/hangul_font.h; scripts/gen_fit3_hangul.py decode() is the same); 0 for any other code point */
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
static int hf_glyph(const VFont *f, VGlyph *g, u32 letter, u32 next) {
    const HFont *h = (const HFont *)f;
    if (letter - 0xac00u >= 11172u && letter - 0x3131u >= 51u) return h->base->glyph(h->base, g, letter, next);
    g->adv_w = HG_W; g->box_w = HG_W; g->box_h = HG_H; g->ofs_x = 0; g->ofs_y = (short)h->ofs_y;
    g->flags = (u8)((g->flags & ~31u) | 1u);                                /* bpp 1, not a placeholder */
    return 1;
}
static const u8 *hf_bitmap(const VFont *f, u32 letter) {
    HFont *h = (HFont *)f; u16 r[HG_GLYPH_ROWS];
    if (!hg_rows(letter, r)) return h->base->bitmap(h->base, letter);
    u8 *o = h->bmp;
    for (u32 y = 0; y < HG_GLYPH_ROWS; y++) {
        u32 e = 0;                                                         /* the row with every dot doubled: 24 bits, the leftmost dot at bit 23 */
        for (u32 x = 0; x < HG_DOTS; x++) if (r[y] >> (HG_DOTS - 1 - x) & 1u) e |= 3u << (HG_W - 2 - 2 * x);
        for (u32 k = 0; k < HG_SCALE; k++) { o[0] = (u8)(e >> 16); o[1] = (u8)(e >> 8); o[2] = (u8)e; o += 3; }
    }
    return h->bmp;
}
/* a copy of the Roboto font `base` with our two functions; the 22 px glyph is centred on the line, which grows to 24 px if it is smaller */
static const void *hf_init(HFont *h, const void *base) {
    mcopy(&h->f, base, sizeof(VFont)); h->base = (const VFont *)base;
    h->f.glyph = hf_glyph; h->f.bitmap = hf_bitmap; h->f.fallback = 0;
    if (h->f.line_height < HG_H + 2) h->f.line_height = HG_H + 2;
    h->ofs_y = h->f.line_height / 2 - HG_H / 2 - h->f.base_line;
    return &h->f;
}
static u32 u8len(u8 c) { return c < 0xc0u ? 1u : c < 0xe0u ? 2u : c < 0xf0u ? 3u : 4u; }
/* a row's label: like set_txt, with room for UTF-8 */
static void set_row(lv_obj_t *lab, char *cache, const char *t) {
    u32 i = 0;
    while (i < ROW_CAP - 1 && t[i] && cache[i] == t[i]) i++;
    if (cache[i] == t[i]) return;
    for (i = 0; i < ROW_CAP - 1 && t[i]; i++) cache[i] = t[i];
    cache[i] = 0; lv_label_set_text(lab, cache);
}
#else
#define set_row set_txt
#endif

typedef struct { char t[LINE_BYTES]; u8 accent, pad[3]; } Line;
typedef struct { u32 magic, theme, tally, keep_on; } SaveFile;

typedef struct {
    Line hist[LINES]; u32 hist_n;
    Line queue[QUEUE]; u32 q_head, q_tail;
    Line cur; u32 cur_len;
    u8 typing, theme, mode, keep_on, ch_run, ch_preset, demo_i, vib_id, dirty, pad[3];
    u32 ch_ms, ch_ref, dirty_t, tally;
    u32 now, last_buzz, last_scan;
    u32 seen[SEEN], seen_n;
    u8 *rec;
    char tmp[TMP_BYTES];
    lv_obj_t *hdr, *sub, *big, *row[LINES], *key[6], *key_lab[6], *rule[2];
    lv_timer_t *timer;
    char c_hdr[TXT_MAX], c_sub[TXT_MAX], c_big[TXT_MAX], c_row[LINES][ROW_CAP];
#ifdef VOX_FW
    HFont hfont;
    lv_obj_t *fx; u8 fx_kind, fx_i, fx_n, fx_pad; u32 fx_t, fx_ms;
#endif
} Vox;

/* ---- helpers (no libc) ---- */
static void buzz(Vox *s, u32 id) { motor_once(id, 1); s->last_buzz = s->now; }
#ifdef VOX_FW
/* ---- CRT animations: a full-screen image on top of everything, its file changed every fx_ms; hidden when it ends. A missing file draws nothing (LVGL refuses the source). ---- */
static void fx_show(Vox *s) {
    char p[48], *b = put(p, FX_PATH);
    *b++ = (char)s->fx_kind; *b++ = (char)('0' + s->theme); b = putn(b, s->fx_i, 2); put(b, ".bin");
    lv_img_set_src(s->fx, p);                                              /* LVGL copies a file path */
}
static void fx_start(Vox *s, u8 kind, u32 frames, u32 ms) {
    if (!s->fx) return;
    s->fx_kind = kind; s->fx_n = (u8)frames; s->fx_i = 0; s->fx_ms = ms; s->fx_t = s->now;
    fx_show(s); lv_obj_clear_flag(s->fx, FL_HIDDEN);
}
static void fx_step(Vox *s) {
    if (!s->fx_n || s->now - s->fx_t < s->fx_ms) return;
    s->fx_t = s->now;
    if (++s->fx_i < s->fx_n) { fx_show(s); return; }
    s->fx_n = 0; lv_obj_add_flag(s->fx, FL_HIDDEN);
}
#endif
static __attribute__((noinline)) void dirty(Vox *s) { s->dirty = 1; s->dirty_t = s->now; }
static __attribute__((noinline)) char *put_pair(char *p, u32 a, u32 b) { p = putn(p, a % 100u, 2); *p++ = ':'; return putn(p, b % 100u, 2); }
static __attribute__((noinline)) void save_now(Vox *s) {
    SaveFile f = { SAVE_MAGIC, s->theme, s->tally, s->keep_on };
    blob_save(SAVE_PATH, &f, sizeof f); s->dirty = 0;
}

#ifdef VOX_FW
/* notification text -> the log: ASCII in upper case, Hangul kept (2 columns), anything else '?'. At most `cols` columns and n - 1 bytes; never cuts a character. */
static char *ascii_upper(char *d, const u8 *src, u32 max, u32 n, u32 cols) {
    u32 i = 0, o = 0, w = 0;
    while (i < max && src[i] && w < cols) {
        u8 c = src[i];
        if (c < 0x80) {                                                    /* a line break stays one (enqueue wraps there), other control characters become spaces */
            if (o + 1 >= n) break;
            d[o++] = (char)(c == '\n' ? '\n' : c < 32 ? ' ' : (c >= 'a' && c <= 'z') ? c - 32 : c); i++; w++; continue;
        }
        if (c >> 4 == 0xe && i + 2 < max && (src[i + 1] & 0xc0) == 0x80 && (src[i + 2] & 0xc0) == 0x80) {
            u32 cp = (c & 15u) << 12 | (src[i + 1] & 63u) << 6 | (src[i + 2] & 63u);
            if (cp - 0xac00u < 11172u || cp - 0x3131u < 51u) {
                if (w + 2 > cols || o + 3 >= n) break;
                d[o] = (char)c; d[o + 1] = (char)src[i + 1]; d[o + 2] = (char)src[i + 2]; o += 3; i += 3; w += 2; continue;
            }
        }
        if (o + 1 >= n) break;
        d[o++] = '?'; w++; i++; while (i < max && (src[i] & 0xc0) == 0x80) i++;
    }
    d[o] = 0; return d + o;
}
#else
static char *ascii_upper(char *d, const u8 *src, u32 max, u32 n) {
    u32 i = 0, o = 0;
    while (i < max && src[i] && o + 1 < n) {
        u8 c = src[i];
        if (c < 0x80) { d[o++] = (char)(c < 32 ? ' ' : (c >= 'a' && c <= 'z') ? c - 32 : c); i++; }
        else { d[o++] = '?'; i++; while (i < max && (src[i] & 0xc0) == 0x80) i++; }
    }
    d[o] = 0; return d + o;
}
#endif

/* ---- queue ---- */
#ifdef VOX_FW
static u32 u8cols(u8 c) { return u8len(c) == 3 ? 2u : 1u; }          /* columns of the character that starts with c: Hangul 2 */
/* the text as log lines of at most COLS columns: words stay whole (a word longer than a line is cut where the line ends), a '\n' of the text starts a new line, spaces at
 * the start of a line and runs of spaces or line breaks are dropped, and a character is never split between lines */
static __attribute__((noinline)) void enqueue(Vox *s, const char *text, u8 accent) {
    u32 i = 0, first = 1;
    for (;;) {
        while (text[i] == ' ' || text[i] == '\n') i++;
        if (!text[i] && !first) break;
        if (s->q_tail - s->q_head >= QUEUE) s->q_head++;
        Line *l = &s->queue[s->q_tail++ % QUEUE];
        u32 p = 0, w = 0;
        if (!accent && first) { l->t[0] = '>'; l->t[1] = ' '; p = w = 2; }
        u32 w0 = w; first = 0;
        while (text[i] && text[i] != '\n') {
            u32 j = i, ww = 0;                                             /* the next word: text[i..j), ww columns */
            while (text[j] && text[j] != ' ' && text[j] != '\n') { ww += u8cols((u8)text[j]); j += u8len((u8)text[j]); }
            u32 gap = w > w0 ? 1u : 0u;
            if (w + gap + ww <= COLS) {
                if (gap) { l->t[p++] = ' '; w++; }
                mcopy(l->t + p, text + i, j - i); p += j - i; w += ww; i = j;
                while (text[i] == ' ') i++;
                continue;
            }
            if (w > w0) break;                                             /* the word starts the next line */
            while (text[i] && text[i] != ' ' && text[i] != '\n' && w + u8cols((u8)text[i]) <= COLS) {   /* longer than a line: cut it */
                u32 n = u8len((u8)text[i]); w += u8cols((u8)text[i]); mcopy(l->t + p, text + i, n); p += n; i += n;
            }
            break;
        }
        l->t[p] = 0; l->accent = accent;
    }
}
#else
static __attribute__((noinline)) void enqueue(Vox *s, const char *text, u8 accent) {
    u32 i = 0;
    do {
        if (s->q_tail - s->q_head >= QUEUE) s->q_head++;
        Line *l = &s->queue[s->q_tail++ % QUEUE];
        u32 p = 0;
        if (!accent && !i) { l->t[0] = '>'; l->t[1] = ' '; p = 2; }
        while (text[i] && p < COLS) l->t[p++] = text[i++];
        l->t[p] = 0; l->accent = accent;
    } while (text[i]);
}
#endif

/* ---- notifications ---- */
static void scan_notices(Vox *s, int announce) {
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
#ifdef VOX_FW
        char *b = ascii_upper(s->tmp, s->rec + NOTICE_TITLE, 0xa2, 40, 15);
        for (char *q = s->tmp; q < b; q++) if (*q == '\n') *q = ' ';            /* a title is one line */
        *b++ = ':'; *b++ = ' ';
        ascii_upper(b, s->rec + NOTICE_TEXT, 0x222, (u32)(s->tmp + sizeof s->tmp - b), QUEUE * COLS);
#else
        char *b = ascii_upper(s->tmp, s->rec + NOTICE_TITLE, 0xa2, 16); *b++ = ':';
        ascii_upper(b, s->rec + NOTICE_TEXT, 0x222, (u32)(s->tmp + sizeof s->tmp - b));
#endif
        enqueue(s, s->tmp, 1);
#ifdef VOX_FW
        fx_start(s, 'n', FX_NOTE, FX_NOTE_MS);
#endif
    }
}

/* ---- drawing ---- */
static __attribute__((noinline)) void style_keys(Vox *s) {
    static const char *const K1[3][3] = {
        { "CHRONO", "PING", "CLR" },
        { "TALLY",  "GO",   "SET" },
        { "VOX",    "+1",   "-1"  },
    };
    static const char *const K2[3] = { "THEME", "VIB", "ON" };
    u32 t = s->theme;
    for (int i = 0; i < 6; i++) {
        int hi = (i == 1 && s->mode == 1 && s->ch_run) || (i == 5 && s->keep_on);
        w_bg(s->key[i], THEME_KEY_BG[t]);
        set_border_width(s->key[i], hi ? 2 : 1);
        set_border_color(s->key[i], hi ? THEME_ACC[t] : THEME_DIM[t]);
        w_tc(s->key_lab[i], hi ? THEME_ACC[t] : THEME_FG[t]);
        const char *lb = i < 3 ? K1[s->mode][i] : K2[i - 3];
        if (i == 1 && s->mode == 1 && s->ch_run) lb = "STOP";
        if (i == 5 && !s->keep_on) lb = "AUTO";
        lv_label_set_text(s->key_lab[i], lb);
    }
}

static __attribute__((noinline)) void render(Vox *s) {
    u32 t = s->theme; char b[ROW_CAP], *p;

    u32 bat = battery_percent_get();
    p = put(b, "PWR"); p = bat <= 100u ? putn(p, bat, 1) : put(p, "--");
    p = put(p, "% STP"); p = putn(p, steps_today(), 1);
    u32 last[3]; hr_last(last); u32 hr = ((u8 *)last)[6];          /* the last measurement (the getter fills all 12 bytes); 0 = none yet */
    p = put(p, " HR"); if (hr) putn(p, hr, 1); else put(p, "--");
    set_txt(s->hdr, s->c_hdr, b);

    if (s->mode == 0) {
        i32 rt[12]; fill8(rt, 0, sizeof rt); rtc_get_time(rt);
        if ((u32)rt[3] < 24u && (u32)rt[2] < 60u && (u32)rt[1] < 60u) {
            p = put_pair(b, (u32)rt[3], (u32)rt[2]); *p++ = ':'; putn(p, (u32)rt[1], 2);
        } else {
            put(b, "--:--:--");
        }
        set_txt(s->big, s->c_big, b);
        set_txt(s->sub, s->c_sub, THEME_NAME[t]);
    } else if (s->mode == 1) {
        u32 ms = s->ch_ms + (s->ch_run ? s->now - s->ch_ref : 0);
        u32 pm = PRESET_MIN[s->ch_preset], target = pm * 60000u;
        u32 disp = target ? (ms < target ? (target - ms + 999u) / 1000u : 0) : ms / 1000u;
        put_pair(b, disp / 60u, disp % 60u);
        set_txt(s->big, s->c_big, b);
        p = put(b, "CHRONO ");
        if (pm) { p = putn(p, pm, 1); put(p, "M"); }
        set_txt(s->sub, s->c_sub, b);
    } else {
        putn(b, s->tally, 4);
        set_txt(s->big, s->c_big, b);
        set_txt(s->sub, s->c_sub, "TALLY COUNTER");
    }

    for (u32 r = 0; r < LINES; r++) {
        lv_obj_t *lab = s->row[r];
        if (r < LINES - 1) {
            i32 idx = (i32)s->hist_n - (i32)(LINES - 1) + (i32)r;
            if (idx < 0) { set_row(lab, s->c_row[r], ""); continue; }
            const Line *l = &s->hist[(u32)idx % LINES];
            set_row(lab, s->c_row[r], l->t); w_tc(lab, l->accent ? THEME_ACC[t] : THEME_FG[t]);
        } else if (s->typing) {
            mcopy(b, s->cur.t, s->cur_len); b[s->cur_len] = '_'; b[s->cur_len + 1] = 0;
            set_row(lab, s->c_row[r], b); w_tc(lab, s->cur.accent ? THEME_ACC[t] : THEME_FG[t]);
        } else {
            set_row(lab, s->c_row[r], ((s->now / 500) & 1) ? "> _" : "> "); w_tc(lab, THEME_FG[t]);
        }
    }
}

static __attribute__((noinline)) void apply_theme(Vox *s) {
    u32 t = s->theme;
    w_tc(s->hdr, THEME_DIM[t]); w_tc(s->sub, THEME_ACC[t]); w_tc(s->big, THEME_FG[t]);
    w_bg(s->rule[0], THEME_DIM[t]); w_bg(s->rule[1], THEME_DIM[t]);
    style_keys(s);
}

/* ---- input ---- */
static void on_key(lv_event_t *e) {
    Vox *s = (Vox *)lv_event_get_user_data(e);
    u32 code = lv_event_get_code(e);
    if (code != EV_CLICKED && code != EV_LONG_PRESSED) return;
    lv_obj_t *k = lv_event_get_target(e);
    int id = 0; while (id < 6 && s->key[id] != k) id++;
    if (code == EV_LONG_PRESSED && id != 2) return;
    s->now = lv_tick_get(); buzz(s, 1);

    switch (id) {
    case 0: s->mode = (u8)((s->mode + 1) % 3); break;
    case 1:
        if (s->mode == 0) enqueue(s, DEMOS[s->demo_i++ & 3], 1);
        else if (s->mode == 1) { if (s->ch_run) { s->ch_ms += s->now - s->ch_ref; s->ch_run = 0; } else { s->ch_ref = s->now; s->ch_run = 1; } }
        else { s->tally++; dirty(s); }
        break;
    case 2:
        if (s->mode == 0) { s->hist_n = 0; s->q_head = s->q_tail; s->typing = 0; }
        else if (s->mode == 1) { s->ch_run = 0; s->ch_ms = 0; if (code == EV_CLICKED) s->ch_preset = (u8)((s->ch_preset + 1) % 6); }
        else { s->tally = (code == EV_LONG_PRESSED || !s->tally) ? 0 : s->tally - 1; dirty(s); }
        break;
    case 3: s->theme = (u8)((s->theme + 1) % THEMES); dirty(s); apply_theme(s); break;
    case 4: s->vib_id = (u8)(s->vib_id % 12 + 1); buzz(s, s->vib_id); { char *p = put(s->tmp, "VIB #"); putn(p, s->vib_id, 1); enqueue(s, s->tmp, 0); } break;
    case 5: s->keep_on ^= 1; w_keep(s->keep_on); dirty(s); break;
    }
    style_keys(s); render(s);
}

/* ---- clock ---- */
static void tick(lv_timer_t *tm) {
    Vox *s = (Vox *)timer_user_data(tm);
    s->now = lv_tick_get();

    if (s->keep_on) wm_touch_keepalive();

    if (s->ch_run && PRESET_MIN[s->ch_preset] && s->ch_ms + (s->now - s->ch_ref) >= (u32)PRESET_MIN[s->ch_preset] * 60000u) {
        s->ch_run = 0; s->ch_ms = 0; buzz(s, 4); enqueue(s, "[CHRONO] TIME UP!", 1); style_keys(s);
    }

    if (!s->typing && s->q_head != s->q_tail) {
        mcopy(&s->cur, &s->queue[s->q_head++ % QUEUE], sizeof(Line));
        s->cur_len = 0; s->typing = 1;
        if (s->cur.accent) buzz(s, 4);
    } else if (s->typing) {
        if (s->cur.t[s->cur_len]) {
#ifdef VOX_FW
            u8 c = (u8)s->cur.t[s->cur_len]; s->cur_len += u8len(c);       /* one character per tick, whatever its UTF-8 length */
            if (c != ' ' && s->now - s->last_buzz >= BUZZ_GAP_MS) buzz(s, 1);
#else
            if (s->cur.t[s->cur_len++] != ' ' && s->now - s->last_buzz >= BUZZ_GAP_MS) buzz(s, 1);
#endif
        } else {
            mcopy(&s->hist[s->hist_n++ % LINES], &s->cur, sizeof(Line));
            s->typing = 0;
        }
    }

    if (s->now - s->last_scan >= SCAN_MS) { s->last_scan = s->now; scan_notices(s, 1); }
#ifdef VOX_FW
    fx_step(s);
#endif
    if (s->dirty && s->now - s->dirty_t > 3000) save_now(s);
    render(s);
}

static __attribute__((noinline)) lv_obj_t *mk_c(lv_obj_t *r, i32 y, const void *f) { return mk_text(r, 0, y, SCREEN_W, f, C_WHITE, ALIGN_CENTER, ""); }

/* ---- app interface ---- */
static void *vox_create(lv_obj_t *root) {
    Vox *s = (Vox *)app_malloc(sizeof(Vox)); if (!s) return 0;
    fill8(s, 0, sizeof(Vox));
    s->rec = (u8 *)app_malloc(NOTICE_REC_SIZE);
    s->now = lv_tick_get(); s->keep_on = 1;
    SaveFile f;
    if (blob_load(SAVE_PATH, &f, sizeof f) && f.magic == SAVE_MAGIC && f.theme < THEMES) {
        s->theme = (u8)f.theme; s->tally = f.tally; s->keep_on = (u8)(f.keep_on ? 1 : 0);
    }
    w_keep(s->keep_on);

    w_bg(root, C_BLACK);
    s->hdr = mk_c(root, 6, FT_LOG);
    s->sub = mk_c(root, 28, FT_LOG);
    s->big = mk_c(root, 62, FT_POINT);
    for (int i = 0; i < 2; i++) s->rule[i] = mk_box(root, 6, 52 + i * 66, SCREEN_W - 12, 1, 0, 0);
#ifdef VOX_FW
    const void *row_font = hf_init(&s->hfont, FT_LOG);                     /* freed with s: the rows are deleted after the screen's DELETE event and never draw again */
#define ROW_FONT row_font
#else
#define ROW_FONT FT_LOG
#endif
    for (u32 r = 0; r < LINES; r++) s->row[r] = mk_text(root, 10, LOG_Y + (i32)r * ROW_H, 236, ROW_FONT, C_WHITE, ALIGN_LEFT, "");
    for (int i = 0; i < 6; i++) {
        s->key[i] = mk_box(root, 3 + (i % 3) * 84, i < 3 ? KEY1_Y : KEY2_Y, 82, KEY_H, 2, C_BLACK);
        s->key_lab[i] = mk_text(s->key[i], 0, 14, 82, FT_LOG, C_WHITE, ALIGN_CENTER, "");
        lv_obj_add_event_cb(s->key[i], on_key, 0, s);
    }

    apply_theme(s);
#ifdef VOX_FW
    s->fx = lv_img_create(root); lv_obj_set_pos(s->fx, 0, 0); lv_obj_add_flag(s->fx, FL_HIDDEN);   /* last child: on top of the terminal */
    if (s->now < FX_BOOT_UNTIL) fx_start(s, 'b', FX_BOOT, FX_BOOT_MS);
#endif
    enqueue(s, "COGITATOR ONLINE", 0);
    scan_notices(s, 0); s->last_scan = s->now;
    s->timer = lv_timer_create(tick, TICK_MS, s);
    render(s);
    return s;
}

static int vox_back(void *st) { (void)st; return 0; }

static void vox_destroy(void *st) {
    Vox *s = (Vox *)st; if (!s) return;
    w_keep(0);
    if (s->timer) lv_timer_del(s->timer);
    if (s->dirty) save_now(s);
    if (s->rec) app_free(s->rec);
    app_free(s);
}

APP_EXPORT(vox, "Death Watch", 0, vox_create, vox_back, vox_destroy)
