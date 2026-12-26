// SPDX-License-Identifier: GPL-2.0-or-later
// Win64 FreeType uses 32-bit FT_Pos and FT_Fixed. The build takes offsets
// into the public FT_FaceRec / FT_GlyphSlotRec structs from freetype-py.
#include <windows.h>
#include <limits.h>
#include <stdio.h>
#include <stdlib.h>
#include "glyphs.h"

static int (*init)(void **);
static int (*set_prop)(void *, const char *, const char *, const void *);
static int (*open_face)(void *, const char *, int, void **);
static int (*set_size)(void *, unsigned, unsigned);
static int (*blend)(void *, unsigned, int *);
static int (*load)(void *, unsigned, int);
static int (*sfnt)(void *, unsigned, int, unsigned char *, unsigned *);
static int (*done_face)(void *);
static int (*done)(void *);
static void *library, *face;
static int checking, moves;
static uint64_t columns, spans, pixels, rolls, transitions;
typedef struct { int x, y; } Point;

static void check(int error, const char *where)
{
    if (error) {
        fprintf(stderr, "DoomType: %s (%d)\n", where, error);
        exit(2);
    }
}

void font_open(const char *font, const char *path, int verify)
{
    HMODULE dll = LoadLibraryA(path);
    check(!dll, "cannot load FreeType");
#define BIND(var, name) var = (void *)GetProcAddress(dll, #name); check(!var, #name)
    BIND(init, FT_Init_FreeType);
    BIND(set_prop, FT_Property_Set);
    BIND(open_face, FT_New_Face);
    BIND(set_size, FT_Set_Pixel_Sizes);
    BIND(blend, FT_Set_Var_Blend_Coordinates);
    BIND(load, FT_Load_Char);
    BIND(sfnt, FT_Load_Sfnt_Table);
    BIND(done_face, FT_Done_Face);
    BIND(done, FT_Done_FreeType);
#undef BIND
    check(init(&library), "FT_Init_FreeType");
    unsigned version = 35;
    check(set_prop(library, "truetype", "interpreter-version", &version), "FT_Property_Set");
    check(open_face(library, font, 0, &face), "FT_New_Face");
    check(set_size(face, 64, 64), "FT_Set_Pixel_Sizes");
    checking = verify;
}

#define IWAD_TAG 0x49574144u
unsigned font_wad_size(void)
{
    unsigned length = 0;
    check(sfnt(face, IWAD_TAG, 0, NULL, &length), "missing IWAD table");
    return length;
}

size_t font_wad_read(unsigned offset, void *buffer, size_t length)
{
    if (!length) return 0;
    check(offset > (unsigned)INT_MAX || length > UINT_MAX, "IWAD range error");
    unsigned bytes = (unsigned)length;
    check(sfnt(face, IWAD_TAG, (int)offset, buffer, &bytes), "IWAD read failed");
    return bytes;
}

void font_close(void)
{
    done_face(face);
    done(library);
    if (checking) {
        printf("DoomType: %llu columns, %llu spans, %llu verified texels, "
               "%llu rolls, %d thrusts, %llu state transitions\n",
               columns, spans, pixels, rolls, moves, transitions);
        check(!columns || !spans || !moves || !rolls || !transitions, "incomplete test");
    }
}

// The slot is valid until the next load. Convert 16.16 blend coordinates to
// the exact integer arguments consumed by GETVARIATION in 2.14 format.
static const Point *run(int glyph, int *args, int required)
{
    for (int i = 0; i < 9; ++i) args[i] *= 4;
    check(blend(face, 9, args), "FT_Set_Var_Blend_Coordinates");
    check(load(face, glyph, 0x8080), "FT_Load_Char (NO_AUTOHINT | PEDANTIC)");
    char *slot = *(char **)((char *)face + SLOT_OFFSET);
    char *outline = slot + OUTLINE_OFFSET;
    check(((short *)outline)[1] < required, "short outline");
    return *(const Point **)(outline + POINTS_OFFSET);
}

int font_roll(int *index, const unsigned char *reference)
{
    int args[9] = {*index};
    Point p = run('R', args, 1)[0];
    if (checking)
        check(p.y != ((*index + 1) & 255) || p.x != reference[p.y], "RNG mismatch");
    *index = p.y;
    ++rolls;
    return p.x;
}

// A NULL timer requests an immediate transition (zero-duration state).
int font_tick(int state, int *timer, int reference)
{
    int tics = timer ? *timer : 0;
    if (timer && (tics < -1 || tics > 16384)) {
        *timer = tics - 1;
        return -1;
    }
    int args[9] = {state, timer ? (tics ? tics : -1) : 0};
    Point p = run('T', args, 1)[0];
    if (checking) {
        int left = timer ? (tics == -1 ? -1 : tics - 1) : 0;
        check(p.y != left || p.x != (left ? -1 : reference), "thinker mismatch");
    }
    if (timer) *timer = p.y;
    if (p.x >= 0) ++transitions;
    return p.x;
}

void font_thrust(int angle, int move, int *mx, int *my, const int *sine)
{
    int args[9] = {angle, move / 32};
    Point p = run('M', args, 1)[0];
    if (checking) {
        check(p.x != ((int64_t)move * sine[angle + 2048] >> 16), "X thrust mismatch");
        check(p.y != ((int64_t)move * sine[angle] >> 16), "Y thrust mismatch");
    }
    *mx += p.x;
    *my += p.y;
    ++moves;
}

void font_column(unsigned char *dest, unsigned char *light, unsigned char *source,
                 unsigned alt, unsigned step, int delta, int count, int stride, int low)
{
    int args[9] = {alt & 4095, (alt >> 12) & 2047, step & 4095, (step >> 12) & 2047, delta, count};
    const Point *points = run('D', args, count);
    for (int i = 0; i < count; ++i) {
        unsigned row = points[i].y;
        if (checking)
            check(row != (((alt + (delta + i) * step) >> 16) & 127), "column mismatch");
        dest[0] = light[source[row & 127]];
        if (low) dest[1] = dest[0];
        dest += stride;
    }
    ++columns;
    pixels += count;
}

void font_span(unsigned char *dest, unsigned char *light, unsigned char *source,
               unsigned position, unsigned step, int count, int low)
{
#define PARTS(n) (((n) >> 16) & 255), ((n) >> 24), ((n) & 255), (((n) >> 8) & 255)
    int args[9] = {PARTS(position), PARTS(step), count};
#undef PARTS
    const Point *points = run('S', args, count);
    for (int i = 0; i < count; ++i) {
        unsigned spot = points[i].y;
        if (checking) {
            unsigned n = position + i * step;
            check(spot != ((n >> 26) | ((n >> 4) & 4032)), "span mismatch");
        }
        unsigned char color = light[source[spot & 4095]];
        *dest++ = color;
        if (low) *dest++ = color;
    }
    ++spans;
    pixels += count;
}
