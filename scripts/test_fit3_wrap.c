/* SPDX-License-Identifier: GPL-3.0-or-later */
/* test_fit3_wrap.c: fit3/vox.c's line wrapping (enqueue, VOX_FW) and notification text (ascii_upper) compiled for the PC. scripts/test_build_fit3_fw.py builds and runs it:
 * each argument is one message; every log line it makes is printed as "<accent>|<text>", one per line, and a line "--" ends a message. */
#include "ui.h"
#define VOX_FW
#include "../fit3/vox.c"
#include <stdio.h>
#include <string.h>

static Vox S;
int main(int argc, char **argv) {
    for (int a = 1; a < argc; a++) {
        memset(&S, 0, sizeof S);
        const char *m = argv[a]; u8 accent = 1;
        if (m[0] == '>') { accent = 0; m++; }                       /* ">text": a system line (with the "> " prompt) */
        else if (m[0] == '!') {                                     /* "!title\ttext": a notification as scan_notices makes it */
            const char *tab = strchr(m, '\t'); char *b = ascii_upper(S.tmp, (const u8 *)m + 1, (u32)(tab - m - 1), 40, 15);
            for (char *q = S.tmp; q < b; q++) if (*q == '\n') *q = ' ';
            *b++ = ':'; *b++ = ' ';
            ascii_upper(b, (const u8 *)tab + 1, 0x222, (u32)(S.tmp + sizeof S.tmp - b), QUEUE * COLS);
            m = S.tmp;
        }
        enqueue(&S, m, accent);
        for (u32 q = S.q_head; q != S.q_tail; q++) printf("%u|%s\n", S.queue[q % QUEUE].accent, S.queue[q % QUEUE].t);
        printf("--\n");
    }
    return 0;
}
