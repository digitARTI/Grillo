/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 *
 * grillo_lettore.exe: starts Grillo's core (grillo --core) and nothing else, with the uiAccess permission
 * of its manifest. It lives in the install's python\ folder, next to python312.dll.
 *
 *   1. DLLs are looked for only in Windows, in this folder and in ..\nativo: PATH no longer counts.
 *   2. The PYTHON* and QT_* variables are removed from the environment.
 *   3. python312.dll is loaded by its full path, from this folder.
 *   4. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --core.
 *   5. Its own arguments are ignored; the exit code is Python's.
 * Exit codes of its own: 120 (python312.dll does not load), 121 (Py_Main missing), 122 (path too long).
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

typedef int (*PyMainFn)(int, wchar_t **);

/* The install folder is the parent of the folder of python312.dll (sys.dllhandle). */
static wchar_t STARTUP[] =
    L"import os, runpy, sys, _winapi\n"
    L"sys.path.insert(0, os.path.dirname(os.path.dirname(_winapi.GetModuleFileName(sys.dllhandle))))\n"
    L"sys.argv = ['grillo', '--core']\n"
    L"runpy.run_module('grillo', run_name='__main__', alter_sys=True)\n";

static int starts_with(const wchar_t *s, const wchar_t *prefix)
{
    return _wcsnicmp(s, prefix, wcslen(prefix)) == 0;
}

/* Removes PYTHON* and QT_* from this process's environment, before Python and its C runtime read it. */
static void clean_environment(void)
{
    for (int removed = 1; removed;) {  /* the block changes as variables go: read it again each time */
        removed = 0;
        wchar_t *block = GetEnvironmentStringsW();
        if (!block)
            return;
        for (wchar_t *v = block; *v; v += wcslen(v) + 1) {
            if (*v == L'=' || !(starts_with(v, L"PYTHON") || starts_with(v, L"QT_")))
                continue;  /* "=C:=C:\..." are the drives' current folders */
            const wchar_t *eq = wcschr(v, L'=');
            wchar_t name[512];
            size_t n = eq ? (size_t)(eq - v) : wcslen(v);
            if (n >= sizeof name / sizeof name[0])
                continue;
            wmemcpy(name, v, n);
            name[n] = 0;
            if (SetEnvironmentVariableW(name, NULL)) {
                removed = 1;
                break;
            }
        }
        FreeEnvironmentStringsW(block);
    }
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;
    wchar_t exe[MAX_PATH * 4], folder[MAX_PATH * 4], path[MAX_PATH * 4];

    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    DWORD n = GetModuleFileNameW(NULL, exe, (DWORD)(sizeof exe / sizeof exe[0]));
    if (n == 0 || n >= sizeof exe / sizeof exe[0])
        return 122;
    wcscpy_s(folder, sizeof folder / sizeof folder[0], exe);
    wchar_t *slash = wcsrchr(folder, L'\\');
    if (!slash)
        return 122;
    *slash = 0;
    AddDllDirectory(folder);
    if (swprintf_s(path, sizeof path / sizeof path[0], L"%s\\..\\nativo", folder) > 0) {
        wchar_t full[MAX_PATH * 4];
        DWORD m = GetFullPathNameW(path, (DWORD)(sizeof full / sizeof full[0]), full, NULL);
        if (m > 0 && m < sizeof full / sizeof full[0])
            AddDllDirectory(full);  /* fails harmlessly if the folder is not there */
    }

    clean_environment();

    if (swprintf_s(path, sizeof path / sizeof path[0], L"%s\\python312.dll", folder) < 0)
        return 122;
    HMODULE python = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!python)
        return 120;
    PyMainFn py_main = (PyMainFn)(void *)GetProcAddress(python, "Py_Main");
    if (!py_main)
        return 121;
    wchar_t *argv[] = {exe, L"-I", L"-X", L"utf8", L"-c", STARTUP, NULL};
    return py_main(6, argv);
}
