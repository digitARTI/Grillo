/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 *
 * grillo_lettore.exe: starts Grillo's core (grillo --core) and nothing else, with the uiAccess permission
 * of its manifest. It lives in the install's python\ folder, next to python312.dll.
 *
 *   1. DLLs are looked for only in Windows, in this folder and in ..\nativo (SetDefaultDllDirectories).
 *   2. A closed environment: only GRILLO_* and the system variables in KEEP stay. SystemRoot, windir, COMSPEC,
 *      PATH and PATHEXT are rebuilt from Windows, never inherited. Everything else goes, among them
 *      __PYVENV_LAUNCHER__ (with -I too, Python takes it as its executable: another ._pth, another pyvenv.cfg),
 *      PYTHON*, QT_*, OPENSSL_* and JAVA_HOME.
 *   3. The current folder is the install folder (the parent of this one).
 *   4. python312.dll is loaded by its full path, from this folder.
 *   5. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --core.
 *   6. Its own arguments are ignored; the exit code is Python's.
 * Exit codes of its own: 120 (python312.dll does not load), 121 (Py_Main missing), 122 (a path too long, or
 * the install folder cannot be the current one),
 * 123 (the environment cannot be set).
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdio.h>
#include <wchar.h>

typedef int (*PyMainFn)(int, wchar_t **);

#define LONG_PATH 4096

/* The install folder is the parent of the folder of python312.dll (sys.dllhandle). */
static wchar_t STARTUP[] =
    L"import os, runpy, sys, _winapi\n"
    L"sys.path.insert(0, os.path.dirname(os.path.dirname(_winapi.GetModuleFileName(sys.dllhandle))))\n"
    L"sys.argv = ['grillo', '--core']\n"
    L"runpy.run_module('grillo', run_name='__main__', alter_sys=True)\n";

/* The inherited variables that stay, besides GRILLO_*: none of them can name code to load. */
static const wchar_t *KEEP[] = {
    L"SystemDrive", L"TEMP", L"TMP", L"USERPROFILE", L"USERNAME", L"USERDOMAIN", L"COMPUTERNAME",
    L"LOCALAPPDATA", L"APPDATA", L"PROGRAMDATA", L"ALLUSERSPROFILE", L"PUBLIC", L"HOMEDRIVE", L"HOMEPATH",
    L"ProgramFiles", L"ProgramFiles(x86)", L"ProgramW6432", L"CommonProgramFiles", L"CommonProgramFiles(x86)",
    L"CommonProgramW6432", L"NUMBER_OF_PROCESSORS", L"PROCESSOR_ARCHITECTURE", L"PROCESSOR_IDENTIFIER",
    L"PROCESSOR_LEVEL", L"PROCESSOR_REVISION", L"OS", NULL};

static const wchar_t PATHEXT[] = L".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC";

static wchar_t name[32768];  /* the longest name Windows allows, with its end */

static int kept(const wchar_t *n)
{
    if (_wcsnicmp(n, L"GRILLO_", 7) == 0)
        return 1;
    for (const wchar_t **k = KEEP; *k; k++)
        if (_wcsicmp(n, *k) == 0)
            return 1;
    return 0;
}

/* Removes every variable that is not kept. GetEnvironmentStringsW gives a copy: it can be read while the
 * environment changes. The "=C:"-style entries (each drive's current folder) are not variables: they stay. */
static int close_environment(void)
{
    wchar_t *block = GetEnvironmentStringsW();
    if (!block)
        return 0;
    int ok = 1;
    for (wchar_t *v = block; *v; v += wcslen(v) + 1) {
        if (*v == L'=')
            continue;
        const wchar_t *eq = wcschr(v, L'=');
        size_t n = eq ? (size_t)(eq - v) : wcslen(v);
        if (n >= sizeof name / sizeof name[0]) {
            ok = 0;
            continue;
        }
        wmemcpy(name, v, n);
        name[n] = 0;
        if (!kept(name) && !SetEnvironmentVariableW(name, NULL))
            ok = 0;
    }
    FreeEnvironmentStringsW(block);
    return ok;
}

#define COUNT(a) (sizeof (a) / sizeof (a)[0])

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;
    static wchar_t exe[LONG_PATH], folder[LONG_PATH], install[LONG_PATH], nativo[LONG_PATH], path[LONG_PATH];
    static wchar_t windows[MAX_PATH], system[MAX_PATH], comspec[MAX_PATH + 16], search[4 * MAX_PATH + LONG_PATH];

    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    DWORD n = GetModuleFileNameW(NULL, exe, (DWORD)COUNT(exe));
    if (n == 0 || n >= COUNT(exe))
        return 122;
    wcscpy_s(folder, COUNT(folder), exe);
    wchar_t *slash = wcsrchr(folder, L'\\');
    if (!slash)
        return 122;
    *slash = 0;
    if (_snwprintf_s(path, COUNT(path), _TRUNCATE, L"%s\\..", folder) < 0)
        return 122;
    n = GetFullPathNameW(path, (DWORD)COUNT(install), install, NULL);
    if (n == 0 || n >= COUNT(install))
        return 122;
    if (_snwprintf_s(nativo, COUNT(nativo), _TRUNCATE, L"%s\\nativo", install) < 0)
        return 122;
    AddDllDirectory(folder);
    AddDllDirectory(nativo);  /* fails harmlessly if the folder is not there */

    n = GetSystemWindowsDirectoryW(windows, (DWORD)COUNT(windows));
    if (n == 0 || n >= COUNT(windows))
        return 123;
    n = GetSystemDirectoryW(system, (DWORD)COUNT(system));
    if (n == 0 || n >= COUNT(system))
        return 123;
    if (_snwprintf_s(comspec, COUNT(comspec), _TRUNCATE, L"%s\\cmd.exe", system) < 0 ||
        _snwprintf_s(search, COUNT(search), _TRUNCATE, L"%s;%s;%s\\Wbem;%s", system, windows, system, nativo) < 0)
        return 122;
    if (!close_environment() ||
        !SetEnvironmentVariableW(L"SystemRoot", windows) || !SetEnvironmentVariableW(L"windir", windows) ||
        !SetEnvironmentVariableW(L"COMSPEC", comspec) || !SetEnvironmentVariableW(L"PATH", search) ||
        !SetEnvironmentVariableW(L"PATHEXT", PATHEXT))
        return 123;
    if (!SetCurrentDirectoryW(install))
        return 122;

    if (_snwprintf_s(path, COUNT(path), _TRUNCATE, L"%s\\python312.dll", folder) < 0)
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
