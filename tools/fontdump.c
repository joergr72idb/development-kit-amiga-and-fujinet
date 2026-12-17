/* fontdump.c - writes the system's default font (GfxBase->DefaultFont) to a text file, for
 * tools/amitext.py (make shot's text screen). Run once on the emulated Amiga: make font.
 *
 *   FONTDUMP FILE
 *
 * FILE: "font XSIZE YSIZE BASELINE LO HI", then per character "c CODE" and YSIZE lines of 0/1
 * (XSIZE columns, the glyph placed as the console draws it: tf_CharLoc offset and width).
 */
#include <stdio.h>
#include <exec/types.h>
#include <graphics/gfxbase.h>
#include <graphics/text.h>
#include <proto/exec.h>

struct GfxBase *GfxBase;

int main(int argc, char **argv)
{
    struct TextFont *tf;
    const UBYTE *data;
    const ULONG *loc;
    FILE *f;
    int c, y, x;

    if (argc < 2)
        return 20;
    GfxBase = (struct GfxBase *)OpenLibrary((STRPTR)"graphics.library", 0);
    if (!GfxBase)
        return 20;
    tf = GfxBase->DefaultFont;
    f = fopen(argv[1], "w");
    if (!f)
        return 20;
    data = (const UBYTE *)tf->tf_CharData;
    loc = (const ULONG *)tf->tf_CharLoc;
    fprintf(f, "font %d %d %d %d %d\n", (int)tf->tf_XSize, (int)tf->tf_YSize, (int)tf->tf_Baseline,
            (int)tf->tf_LoChar, (int)tf->tf_HiChar);
    for (c = tf->tf_LoChar; c <= tf->tf_HiChar; ++c) {
        ULONG l = loc[c - tf->tf_LoChar];
        int off = (int)(l >> 16), w = (int)(l & 0xFFFF);
        fprintf(f, "c %d\n", c);
        for (y = 0; y < tf->tf_YSize; ++y) {
            for (x = 0; x < tf->tf_XSize; ++x) {
                int bit = 0;
                if (x < w) {
                    int b = off + x;
                    bit = (data[y * tf->tf_Modulo + (b >> 3)] >> (7 - (b & 7))) & 1;
                }
                fputc(bit ? '1' : '0', f);
            }
            fputc('\n', f);
        }
    }
    fclose(f);
    CloseLibrary((struct Library *)GfxBase);
    printf("font written: %dx%d, characters %d-%d\n", (int)tf->tf_XSize, (int)tf->tf_YSize,
           (int)tf->tf_LoChar, (int)tf->tf_HiChar);
    return 0;
}
