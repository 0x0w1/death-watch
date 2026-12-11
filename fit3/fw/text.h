/* SPDX-License-Identifier: GPL-3.0-or-later */
/* text.h: notification text for the log of the firmware-mode watch face (fit3/fw/face.c), kept apart so that scripts/test_fit3_wrap.c can test it on a PC.
 *
 * The log font (fit3/fw/fonts.h, drawn doubled) is monospaced: a Latin character is TX_CW_ASCII px wide, a Hangul one TX_CW_HANGUL. Lines are measured in pixels
 * and wrapped between words: a word that does not fit the rest of the line starts the next one, only a word longer than a whole line is cut, a '\n' of the message
 * starts a new line, spaces at the start of a line and runs of spaces or line breaks are dropped, and a UTF-8 character is never split. */
#define TX_CW_ASCII 14
#define TX_CW_HANGUL 24
#define TX_LINE_W 228                                                    /* the width of a log row */
#define TX_LINE_BYTES 32                                                 /* 9 Hangul (27 bytes) or 16 Latin characters at most, and the NUL */
#define TX_QUEUE 8

typedef struct { char t[TX_LINE_BYTES]; u8 accent, pad[3]; } Line;
typedef struct { Line q[TX_QUEUE]; u32 head, tail; } LineQ;

static u32 tx_len(u8 c) { return c < 0xc0u ? 1u : c < 0xe0u ? 2u : c < 0xf0u ? 3u : 4u; }
static int tx_hangul(u32 cp) { return cp - 0xac00u < 11172u || cp - 0x3131u < 51u; }
static u32 tx_cw(u8 c) { return tx_len(c) == 3 ? TX_CW_HANGUL : TX_CW_ASCII; }   /* the text only holds ASCII and 3-byte Hangul */

/* notification text -> the log: ASCII in upper case, a line break kept, other control characters as spaces, Hangul kept, anything else '?'.
 * At most maxw pixels and n - 1 bytes; never cuts a character. */
static char *tx_convert(char *d, const u8 *src, u32 max, u32 n, u32 maxw) {
    u32 i = 0, o = 0, w = 0;
    while (i < max && src[i] && w < maxw) {
        u8 c = src[i];
        if (c < 0x80) {
            if (o + 1 >= n) break;
            d[o++] = (char)(c == '\n' ? '\n' : c < 32 ? ' ' : (c >= 'a' && c <= 'z') ? c - 32 : c); i++; w += TX_CW_ASCII; continue;
        }
        if (c >> 4 == 0xe && i + 2 < max && (src[i + 1] & 0xc0) == 0x80 && (src[i + 2] & 0xc0) == 0x80) {
            u32 cp = (c & 15u) << 12 | (src[i + 1] & 63u) << 6 | (src[i + 2] & 63u);
            if (tx_hangul(cp)) {
                if (w + TX_CW_HANGUL > maxw || o + 3 >= n) break;
                d[o] = (char)c; d[o + 1] = (char)src[i + 1]; d[o + 2] = (char)src[i + 2]; o += 3; i += 3; w += TX_CW_HANGUL; continue;
            }
        }
        if (o + 1 >= n) break;
        d[o++] = '?'; w += TX_CW_ASCII; i++; while (i < max && (src[i] & 0xc0) == 0x80) i++;
    }
    d[o] = 0; return d + o;
}

/* the text as log lines in q; a system line (accent 0) starts with the "> " prompt. The oldest unread line is dropped when q is full. */
static void tx_wrap(LineQ *q, const char *text, u8 accent) {
    u32 i = 0, first = 1;
    for (;;) {
        while (text[i] == ' ' || text[i] == '\n') i++;
        if (!text[i] && !first) break;
        if (q->tail - q->head >= TX_QUEUE) q->head++;
        Line *l = &q->q[q->tail++ % TX_QUEUE];
        u32 p = 0, w = 0;
        if (!accent && first) { l->t[0] = '>'; l->t[1] = ' '; p = 2; w = 2 * TX_CW_ASCII; }
        u32 w0 = w; first = 0;
        while (text[i] && text[i] != '\n') {
            u32 j = i, ww = 0;                                           /* the next word: text[i..j), ww px */
            while (text[j] && text[j] != ' ' && text[j] != '\n') { ww += tx_cw((u8)text[j]); j += tx_len((u8)text[j]); }
            u32 gap = w > w0 ? TX_CW_ASCII : 0u;
            if (w + gap + ww <= TX_LINE_W) {
                if (gap) { l->t[p++] = ' '; w += gap; }
                for (u32 k = i; k < j; k++) l->t[p++] = text[k];
                w += ww; i = j;
                while (text[i] == ' ') i++;
                continue;
            }
            if (w > w0) break;                                           /* the word starts the next line */
            while (text[i] && text[i] != ' ' && text[i] != '\n' && w + tx_cw((u8)text[i]) <= TX_LINE_W) {   /* longer than a line: cut it */
                u32 n = tx_len((u8)text[i]); w += tx_cw((u8)text[i]);
                for (u32 k = 0; k < n; k++) l->t[p++] = text[i + k];
                i += n;
            }
            break;
        }
        l->t[p] = 0; l->accent = accent;
    }
}
