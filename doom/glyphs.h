// SPDX-License-Identifier: GPL-2.0-or-later
#ifndef DOOMTYPE_H
#define DOOMTYPE_H
#include <stdint.h>
#include <stddef.h>

void font_open(const char *font, const char *library, int verify);
void font_close(void);
unsigned font_wad_size(void);
size_t font_wad_read(unsigned offset, void *buffer, size_t length);
int font_roll(int *index, const unsigned char *reference);
int font_tick(int state, int *timer, int reference);
void font_thrust(int angle, int move, int *mx, int *my, const int *sine);
void font_column(unsigned char *dest, unsigned char *light, unsigned char *source,
                 unsigned alt, unsigned step, int delta, int count, int stride, int low);
void font_span(unsigned char *dest, unsigned char *light, unsigned char *source,
               unsigned position, unsigned step, int count, int low);
#endif
