// Start embedded Python in the app process, keeping Cadence's Dock identity.
#include <dlfcn.h>
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <wchar.h>

static int failed(void) {
    execl("/usr/bin/osascript", "osascript", "-e",
          "display alert \"Cadence couldn’t start\" message "
          "\"Please extract a fresh copy of Cadence.app from the ZIP.\"",
          (char *)NULL);
    return 1;
}

int main(void) {
    char executable[PATH_MAX], contents[PATH_MAX], library[PATH_MAX];
    char home[PATH_MAX], script[PATH_MAX];
    uint32_t size = sizeof(executable);
    if (_NSGetExecutablePath(executable, &size) || !realpath(executable, contents))
        return failed();
    for (int i = 0; i < 2; i++) {
        char *slash = strrchr(contents, '/');
        if (!slash) return failed();
        *slash = '\0';
    }
    if (snprintf(library, PATH_MAX, "%s/Frameworks/libpython3.12.dylib", contents) >= PATH_MAX ||
        snprintf(home, PATH_MAX, "%s/Resources/runtime", contents) >= PATH_MAX ||
        snprintf(script, PATH_MAX, "%s/Resources/player/mac_main.py", contents) >= PATH_MAX)
        return failed();

    void *python = dlopen(library, RTLD_NOW | RTLD_GLOBAL);
    if (!python) return failed();
    wchar_t *(*decode)(const char *, size_t *) = dlsym(python, "Py_DecodeLocale");
    void (*set_home)(const wchar_t *) = dlsym(python, "Py_SetPythonHome");
    int (*run)(int, char **) = dlsym(python, "Py_BytesMain");
    if (!decode || !set_home || !run) return failed();
    wchar_t *wide_home = decode(home, NULL);
    if (!wide_home) return failed();
    set_home(wide_home);
    char *args[] = {executable, "-I", "-B", "-S", script, NULL};
    if (run(5, args)) return failed();
    return 0;
}
