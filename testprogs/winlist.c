#include <windows.h>
#include <stdio.h>
#include <string.h>

struct winlist_state {
    int visible_only;
    int count;
};

static void print_utf8(const WCHAR *text)
{
    char buf[1024];
    if (!WideCharToMultiByte(CP_UTF8, 0, text, -1, buf, sizeof(buf), NULL, NULL))
        buf[0] = '\0';
    fputs(buf, stdout);
}

static BOOL CALLBACK visit(HWND hwnd, LPARAM lparam)
{
    struct winlist_state *state = (struct winlist_state *)lparam;
    WCHAR title[512];
    WCHAR cls[256];
    DWORD pid = 0;
    RECT rect;
    WCHAR image[MAX_PATH];
    DWORD image_len = MAX_PATH;
    HANDLE process;
    int visible = IsWindowVisible(hwnd) ? 1 : 0;

    if (state->visible_only && !visible)
        return TRUE;
    title[0] = cls[0] = image[0] = 0;
    GetWindowTextW(hwnd, title, 512);
    GetClassNameW(hwnd, cls, 256);
    GetWindowThreadProcessId(hwnd, &pid);
    GetWindowRect(hwnd, &rect);
    process = OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, FALSE, pid);
    if (process) {
        if (!QueryFullProcessImageNameW(process, 0, image, &image_len))
            image[0] = 0;
        CloseHandle(process);
    }
    printf("window pid=%lu visible=%d rect=%ld,%ld,%ld,%ld class=\"", (unsigned long)pid, visible,
           rect.left, rect.top, rect.right, rect.bottom);
    print_utf8(cls);
    fputs("\" title=\"", stdout);
    print_utf8(title);
    fputs("\" image=\"", stdout);
    print_utf8(image);
    fputs("\"\n", stdout);
    state->count++;
    return TRUE;
}

int main(int argc, char **argv)
{
    struct winlist_state state;
    state.visible_only = 1;
    state.count = 0;
    if (argc > 1 && strcmp(argv[1], "--all") == 0)
        state.visible_only = 0;
    else if (argc > 1) {
        fprintf(stderr, "usage: gp-winlist [--all]\n");
        return 2;
    }
    if (!EnumWindows(visit, (LPARAM)&state)) {
        fprintf(stderr, "EnumWindows failed: %lu\n", (unsigned long)GetLastError());
        return 1;
    }
    printf("windows=%d\n", state.count);
    fflush(stdout);
    return 0;
}
