// SPDX-License-Identifier: GPL-2.0-or-later
// doomgeneric platform callbacks for a 320x200 framebuffer and a 4:3 window.
#include <windows.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "doomgeneric.h"
#include "doomkeys.h"
#include "glyphs.h"

static HWND window;
static unsigned short queue[256];
static unsigned char head, tail, held[256];
static int verify;
static uint32_t clock_ms;
static const BITMAPINFO dib = {{sizeof(BITMAPINFOHEADER), 320, -200, 1, 32, BI_RGB}};

static unsigned char translate(unsigned key)
{
    switch (key) {
    case VK_UP: case 'W': return KEY_UPARROW;
    case VK_DOWN: case 'S': return KEY_DOWNARROW;
    case VK_LEFT: return KEY_LEFTARROW;
    case VK_RIGHT: return KEY_RIGHTARROW;
    case 'A': return KEY_STRAFE_L;
    case 'D': return KEY_STRAFE_R;
    case VK_CONTROL: return KEY_FIRE;
    case VK_SPACE: case 'E': return KEY_USE;
    case VK_SHIFT: return KEY_RSHIFT;
    case VK_MENU: return KEY_RALT;
    case VK_BACK: return KEY_BACKSPACE;
    case VK_OEM_PLUS: return KEY_EQUALS;
    case VK_OEM_MINUS: return KEY_MINUS;
    case VK_PAUSE: return KEY_PAUSE;
    case VK_F11: return KEY_F11;
    case VK_F12: return KEY_F12;
    default:
        if (key >= VK_F1 && key <= VK_F10) return KEY_F1 + key - VK_F1;
        if (key >= 'A' && key <= 'Z') return key + 32;
        return key < 128 ? key : 0;
    }
}

static void post(unsigned key, int down)
{
    if (key > 255 || held[key] == down) return;
    held[key] = down;
    queue[tail++] = (down << 8) | translate(key);
}

static void paint(HDC dc)
{
    RECT r;
    GetClientRect(window, &r);
    int unit = min(r.right / 4, r.bottom / 3);
    SetStretchBltMode(dc, COLORONCOLOR);
    StretchDIBits(dc, (r.right - unit * 4) / 2, (r.bottom - unit * 3) / 2,
                  unit * 4, unit * 3, 0, 0, 320, 200, DG_ScreenBuffer, &dib, DIB_RGB_COLORS, SRCCOPY);
}

static LRESULT CALLBACK events(HWND hwnd, UINT msg, WPARAM key, LPARAM data)
{
    switch (msg) {
    case WM_KEYDOWN: case WM_KEYUP: post((unsigned)key, msg == WM_KEYDOWN); return 0;
    case WM_SYSKEYDOWN: case WM_SYSKEYUP:
        if (key == VK_F10 || key == VK_MENU) {
            post((unsigned)key, msg == WM_SYSKEYDOWN);
            return 0;
        }
        break;
    case WM_KILLFOCUS:
        for (int i = 0; i < 256; i++) if (held[i]) post(i, 0);
        return 0;
    case WM_PAINT: {
        PAINTSTRUCT ps;
        HDC dc = BeginPaint(hwnd, &ps);
        if (window) paint(dc);
        EndPaint(hwnd, &ps);
        return 0;
    }
    case WM_DESTROY: exit(0);
    }
    return DefWindowProcA(hwnd, msg, key, data);
}

void DG_Init(void)
{
    if (verify) return;
    WNDCLASSA wc = {0};
    wc.lpfnWndProc = events;
    wc.hInstance = GetModuleHandle(NULL);
    wc.hCursor = LoadCursor(NULL, IDC_ARROW);
    wc.hbrBackground = GetStockObject(BLACK_BRUSH);
    wc.lpszClassName = "DoomType";
    wc.style = CS_HREDRAW | CS_VREDRAW;
    RECT r = {0, 0, 960, 720};
    AdjustWindowRect(&r, WS_OVERLAPPEDWINDOW, FALSE);
    if (!RegisterClassA(&wc)) exit(2);
    window = CreateWindowA(wc.lpszClassName, "DoomType", WS_OVERLAPPEDWINDOW,
        CW_USEDEFAULT, CW_USEDEFAULT, r.right-r.left, r.bottom-r.top, NULL, NULL, wc.hInstance, NULL);
    if (!window) exit(2);
    ShowWindow(window, SW_SHOW);
}

void DG_SetWindowTitle(const char *title)
{
    char caption[256];
    snprintf(caption, sizeof(caption), "DoomType  /  %.100s     WASD move    Arrows turn    Ctrl fire    Space use    Esc menu", title);
    if (window) SetWindowTextA(window, caption);
}

void DG_DrawFrame(void)
{
    if (verify) return;
    MSG msg;
    while (PeekMessage(&msg, NULL, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessage(&msg);
    }
    HDC dc = GetDC(window);
    paint(dc);
    ReleaseDC(window, dc);
}

void DG_SleepMs(uint32_t ms) { if (verify) clock_ms += ms; else Sleep(ms); }
uint32_t DG_GetTicksMs(void) { return verify ? clock_ms++ : GetTickCount(); }

int DG_GetKey(int *pressed, unsigned char *key)
{
    if (head == tail) return 0;
    unsigned short item = queue[head++];
    *pressed = item >> 8;
    *key = (unsigned char)item;
    return 1;
}

int main(int argc, char **argv)
{
    if (argc < 5) return 2;
    verify = !strcmp(argv[3], "verify");
    font_open(argv[1], argv[2], verify);
    argv[3] = argv[0];
    doomgeneric_Create(argc - 3, argv + 3);
    if (!verify) for (;;) doomgeneric_Tick();

    DWORD start = GetTickCount();
    for (int i = 0; i < 110; i++) {
        if (i == 32) post('W', 1);
        if (i == 46) post('W', 0);
        if (i == 48) post(VK_RIGHT, 1);
        if (i == 78) post(VK_RIGHT, 0);
        if (i == 80) post(VK_CONTROL, 1);
        doomgeneric_Tick();
        if (i == 31 || i == 90) {
            FILE *fp = fopen(i == 31 ? "start.bgra" : "action.bgra", "wb");
            if (!fp || fwrite(DG_ScreenBuffer, 4, 320*200, fp) != 320*200) return 2;
            fclose(fp);
        }
    }
    printf("110 ticks in %lu ms (headless)\n", GetTickCount() - start);
    font_close();
    return 0;
}
