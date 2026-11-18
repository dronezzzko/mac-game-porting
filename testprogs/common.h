#ifndef GP_COMMON_H
#define GP_COMMON_H

#include <windows.h>
#include <stdio.h>

enum gp_exit {
    GP_EXIT_PASS = 0,
    GP_EXIT_USAGE = 2,
    GP_EXIT_WINDOW = 10,
    GP_EXIT_FACTORY = 11,
    GP_EXIT_DEVICE = 12,
    GP_EXIT_SWAPCHAIN = 13,
    GP_EXIT_RENDER = 14,
    GP_EXIT_PRESENT = 15,
    GP_EXIT_READBACK = 16,
    GP_EXIT_CLOSED = 17
};

struct gp_options {
    int frames;
    int seconds;
    int width;
    int height;
    const char *report_path;
};

struct gp_report {
    FILE *file;
};

#define GP_EXPECT_R 51
#define GP_EXPECT_G 102
#define GP_EXPECT_B 153
#define GP_EXPECT_A 255

int gp_parse_args(int argc, char **argv, struct gp_options *opt, const char *program);
HWND gp_create_window(const char *title, int width, int height);
int gp_pump_messages(void);
void gp_report_open(struct gp_report *r, const char *path);
void gp_report(struct gp_report *r, const char *key, const char *fmt, ...);
void gp_report_close(struct gp_report *r);
double gp_now_ms(void);
void gp_frame_color(int frame, int final_frame, float rgba[4]);
int gp_pixel_matches(const unsigned char *px);
void gp_wide_to_utf8(const WCHAR *src, char *dst, int dst_size);
int gp_finish(struct gp_report *r, int code, const char *reason);

#endif
