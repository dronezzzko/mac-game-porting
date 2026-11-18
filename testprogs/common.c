#include "common.h"

#include <math.h>
#include <stdarg.h>
#include <stdlib.h>
#include <string.h>

static int g_window_closed;

static LRESULT CALLBACK gp_wndproc(HWND hwnd, UINT msg, WPARAM wparam, LPARAM lparam)
{
    switch (msg) {
    case WM_CLOSE:
        g_window_closed = 1;
        DestroyWindow(hwnd);
        return 0;
    case WM_DESTROY:
        PostQuitMessage(0);
        return 0;
    default:
        return DefWindowProcA(hwnd, msg, wparam, lparam);
    }
}

static int parse_positive(const char *text, int *out)
{
    char *end = NULL;
    long value = strtol(text, &end, 10);
    if (end == text || *end != '\0' || value <= 0 || value > 1000000)
        return 0;
    *out = (int)value;
    return 1;
}

int gp_parse_args(int argc, char **argv, struct gp_options *opt, const char *program)
{
    int i;
    opt->frames = 180;
    opt->seconds = 3;
    opt->width = 960;
    opt->height = 540;
    opt->report_path = NULL;
    for (i = 1; i < argc; i++) {
        const char *arg = argv[i];
        const char *value = (i + 1 < argc) ? argv[i + 1] : NULL;
        int ok = 1;
        if (strcmp(arg, "--frames") == 0 && value)
            ok = parse_positive(value, &opt->frames), i++;
        else if (strcmp(arg, "--seconds") == 0 && value)
            ok = parse_positive(value, &opt->seconds), i++;
        else if (strcmp(arg, "--width") == 0 && value)
            ok = parse_positive(value, &opt->width), i++;
        else if (strcmp(arg, "--height") == 0 && value)
            ok = parse_positive(value, &opt->height), i++;
        else if (strcmp(arg, "--report") == 0 && value)
            opt->report_path = value, i++;
        else
            ok = 0;
        if (!ok) {
            fprintf(stderr,
                    "usage: %s [--frames N] [--seconds N] [--width N] [--height N] [--report PATH]\n",
                    program);
            return 0;
        }
    }
    return 1;
}

HWND gp_create_window(const char *title, int width, int height)
{
    WNDCLASSEXA wc;
    RECT rect = {0, 0, width, height};
    HINSTANCE inst = GetModuleHandleA(NULL);
    HWND hwnd;

    memset(&wc, 0, sizeof(wc));
    wc.cbSize = sizeof(wc);
    wc.style = CS_HREDRAW | CS_VREDRAW;
    wc.lpfnWndProc = gp_wndproc;
    wc.hInstance = inst;
    wc.hCursor = LoadCursorA(NULL, (LPCSTR)IDC_ARROW);
    wc.lpszClassName = "gp_smoke_window";
    if (!RegisterClassExA(&wc))
        return NULL;
    AdjustWindowRect(&rect, WS_OVERLAPPEDWINDOW, FALSE);
    hwnd = CreateWindowExA(0, wc.lpszClassName, title, WS_OVERLAPPEDWINDOW | WS_VISIBLE,
                           CW_USEDEFAULT, CW_USEDEFAULT, rect.right - rect.left,
                           rect.bottom - rect.top, NULL, NULL, inst, NULL);
    if (hwnd) {
        ShowWindow(hwnd, SW_SHOW);
        UpdateWindow(hwnd);
    }
    return hwnd;
}

int gp_pump_messages(void)
{
    MSG msg;
    while (PeekMessageA(&msg, NULL, 0, 0, PM_REMOVE)) {
        if (msg.message == WM_QUIT)
            g_window_closed = 1;
        TranslateMessage(&msg);
        DispatchMessageA(&msg);
    }
    return !g_window_closed;
}

void gp_report_open(struct gp_report *r, const char *path)
{
    r->file = NULL;
    if (path) {
        r->file = fopen(path, "w");
        if (!r->file)
            fprintf(stderr, "warning: cannot open report file %s\n", path);
    }
}

void gp_report(struct gp_report *r, const char *key, const char *fmt, ...)
{
    char value[512];
    va_list ap;
    va_start(ap, fmt);
    vsnprintf(value, sizeof(value), fmt, ap);
    va_end(ap);
    printf("%s=%s\n", key, value);
    fflush(stdout);
    if (r->file) {
        fprintf(r->file, "%s=%s\n", key, value);
        fflush(r->file);
    }
}

void gp_report_close(struct gp_report *r)
{
    if (r->file)
        fclose(r->file);
    r->file = NULL;
}

double gp_now_ms(void)
{
    static LARGE_INTEGER freq;
    LARGE_INTEGER now;
    if (!freq.QuadPart)
        QueryPerformanceFrequency(&freq);
    QueryPerformanceCounter(&now);
    return (double)now.QuadPart * 1000.0 / (double)freq.QuadPart;
}

void gp_frame_color(int frame, int final_frame, float rgba[4])
{
    if (final_frame) {
        rgba[0] = GP_EXPECT_R / 255.0f;
        rgba[1] = GP_EXPECT_G / 255.0f;
        rgba[2] = GP_EXPECT_B / 255.0f;
        rgba[3] = 1.0f;
        return;
    }
    rgba[0] = 0.5f + 0.5f * (float)sin(frame * 0.050);
    rgba[1] = 0.5f + 0.5f * (float)sin(frame * 0.031 + 2.0);
    rgba[2] = 0.5f + 0.5f * (float)sin(frame * 0.017 + 4.0);
    rgba[3] = 1.0f;
}

static int near_value(int actual, int expected)
{
    return abs(actual - expected) <= 1;
}

int gp_pixel_matches(const unsigned char *px)
{
    return near_value(px[0], GP_EXPECT_R) && near_value(px[1], GP_EXPECT_G) &&
           near_value(px[2], GP_EXPECT_B) && near_value(px[3], GP_EXPECT_A);
}

void gp_wide_to_utf8(const WCHAR *src, char *dst, int dst_size)
{
    if (!WideCharToMultiByte(CP_UTF8, 0, src, -1, dst, dst_size, NULL, NULL))
        snprintf(dst, (size_t)dst_size, "unknown");
}

int gp_finish(struct gp_report *r, int code, const char *reason)
{
    gp_report(r, "result", "%s", code == GP_EXIT_PASS ? "pass" : "fail");
    gp_report(r, "exit_code", "%d", code);
    if (reason)
        gp_report(r, "reason", "%s", reason);
    gp_report_close(r);
    return code;
}
