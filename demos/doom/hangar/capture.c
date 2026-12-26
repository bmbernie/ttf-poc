// SPDX-License-Identifier: GPL-2.0-or-later
// Build-time E1M1 scenery only. No weapons, HUD or monsters in the output.
#include <stdio.h>
#include "doomstat.h"
#include "r_main.h"
#include "i_video.h"

extern int viewangleoffset;

int capture(void)
{
    FILE *poses = fopen("poses.txt", "r");
    FILE *images = fopen("views.bin", "wb");
    player_t *p = &players[0];
    int x, y, direction;
    if (!poses || !images || !p->mo || viewwidth != 320 || viewheight != 168)
        return 3;
    // A nonzero side-view offset suppresses the player's weapon.
    viewangleoffset = 1;
    while (fscanf(poses, "%d %d %d", &x, &y, &direction) == 3) {
        p->mo->x = x * FRACUNIT;
        p->mo->y = y * FRACUNIT;
        p->mo->angle = ANG90 * (1u - direction) - 1;
        p->mo->subsector = R_PointInSubsector(p->mo->x, p->mo->y);
        p->viewz = p->mo->subsector->sector->floorheight + 41 * FRACUNIT;
        R_RenderPlayerView(p);
        if (fwrite(I_VideoBuffer, 1, 320 * 168, images) != 320 * 168)
            return 4;
    }
    fclose(poses);
    return fclose(images);
}
