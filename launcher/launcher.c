#include <CoreFoundation/CoreFoundation.h>
#include <errno.h>
#include <spawn.h>
#include <sys/wait.h>
#include <unistd.h>

extern char **environ;

enum {
    EXIT_SPAWN_FAILED = 87,
    EXIT_DAMAGED = 90,
    EXIT_TOOL_MISSING = 93,
    SHELL_CANNOT_EXECUTE = 126,
    SHELL_NOT_FOUND = 127
};

static void alert(CFStringRef message)
{
    CFUserNotificationDisplayAlert(0, kCFUserNotificationStopAlertLevel, NULL, NULL, NULL,
                                   CFSTR("This game could not start"), message, CFSTR("OK"), NULL,
                                   NULL, NULL);
}

static int tool_missing(void)
{
    alert(CFSTR("gameport is missing or was moved. Run ./setup in your gameport folder; your games "
                "and saves are safe."));
    return EXIT_TOOL_MISSING;
}

static int plist_string(CFBundleRef bundle, CFStringRef key, char *out, CFIndex size)
{
    CFTypeRef value = CFBundleGetValueForInfoDictionaryKey(bundle, key);
    return value != NULL && CFGetTypeID(value) == CFStringGetTypeID() &&
           CFStringGetCString((CFStringRef)value, out, size, kCFStringEncodingUTF8);
}

int main(void)
{
    char tool[4096];
    char game_id[256];
    CFBundleRef bundle = CFBundleGetMainBundle();
    char *argv[6];
    pid_t pid;
    int status = 0;

    if (bundle == NULL || !plist_string(bundle, CFSTR("GameportTool"), tool, sizeof tool) ||
        !plist_string(bundle, CFSTR("GameportGameId"), game_id, sizeof game_id)) {
        alert(CFSTR("This launcher is damaged. Rebuild it with: gameport game launcher <id> rebuild"));
        return EXIT_DAMAGED;
    }
    if (access(tool, X_OK) != 0)
        return tool_missing();
    argv[0] = tool;
    argv[1] = "game";
    argv[2] = "launch";
    argv[3] = game_id;
    argv[4] = "--from-launcher";
    argv[5] = NULL;
    if (posix_spawn(&pid, tool, NULL, NULL, argv, environ) != 0) {
        alert(CFSTR("gameport could not be started."));
        return EXIT_SPAWN_FAILED;
    }
    while (waitpid(pid, &status, 0) < 0) {
        if (errno != EINTR)
            return EXIT_SPAWN_FAILED;
    }
    if (!WIFEXITED(status))
        return 1;
    /* The tool is the root's bin/gameport, a sh script that execs the checkout's bin/gameport: sh exits 126
       or 127 when that checkout was moved or deleted (build-150). */
    if (WEXITSTATUS(status) == SHELL_CANNOT_EXECUTE || WEXITSTATUS(status) == SHELL_NOT_FOUND)
        return tool_missing();
    return WEXITSTATUS(status);
}
