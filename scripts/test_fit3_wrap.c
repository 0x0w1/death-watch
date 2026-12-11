/* SPDX-License-Identifier: GPL-3.0-or-later */
/* test_fit3_wrap.c: the log text of the firmware-mode watch face (fit3/fw/text.h: tx_convert, tx_wrap) compiled for the PC. scripts/test_build_fit3_fw.py builds and
 * runs it: each argument is one message; every log line it makes is printed as "<accent>|<text>", one per line, and a line "--" ends a message. */
#include "ui.h"
#include "../fit3/fw/text.h"
#include <stdio.h>
#include <string.h>

static LineQ Q; static char T[128];
int main(int argc, char **argv) {
    for (int a = 1; a < argc; a++) {
        memset(&Q, 0, sizeof Q);
        const char *m = argv[a]; u8 accent = 1;
        if (m[0] == '>') { accent = 0; m++; }                       /* ">text": a system line (with the "> " prompt) */
        else if (m[0] == '!') {                                     /* "!title\ttext": a notification as face.c scan_notices makes it */
            const char *tab = strchr(m, '\t'); char *b = tx_convert(T, (const u8 *)m + 1, (u32)(tab - m - 1), 40, 15 * TX_CW_ASCII);
            for (char *q = T; q < b; q++) if (*q == '\n') *q = ' ';
            *b++ = ':'; *b++ = ' ';
            tx_convert(b, (const u8 *)tab + 1, 0x222, (u32)(T + sizeof T - b), TX_QUEUE * TX_LINE_W);
            m = T;
        }
        tx_wrap(&Q, m, accent);
        for (u32 q = Q.head; q != Q.tail; q++) printf("%u|%s\n", Q.q[q % TX_QUEUE].accent, Q.q[q % TX_QUEUE].t);
        printf("--\n");
    }
    return 0;
}
