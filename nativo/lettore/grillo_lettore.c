/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 *
 * grillo_lettore.exe: starts Grillo's core (grillo --core) and nothing else, with the uiAccess permission
 * of its manifest. It lives in the install's python\ folder, next to python312.dll.
 *
 *   1. DLLs are looked for only in Windows, in this folder and in ..\nativo (SetDefaultDllDirectories).
 *   2. A closed environment: only the variables in GRILLO and KEEP stay. SystemRoot, windir, SystemDrive,
 *      COMSPEC, PATH and PATHEXT are rebuilt from Windows, the protected folders (ProgramFiles, ProgramData...)
 *      from HKLM: never inherited. Everything else goes, among them
 *      __PYVENV_LAUNCHER__ (with -I too, Python takes it as its executable: another ._pth, another pyvenv.cfg),
 *      PYTHON*, QT_*, OPENSSL_* and JAVA_HOME.
 *   3. The current folder is the install folder (the parent of this one).
 *   4. python312.dll is loaded by its full path, from this folder.
 *   5. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --core.
 *   6. Its only argument may be the uuid of the start file the supervisor wrote (grillo/core_launch.py): AppInfo,
 *      which starts a uiAccess program, does not pass on the caller's environment, so GRILLO_CHANNEL comes in
 *      that file. If it is a uuid4 in lowercase (valid_uuid), the core gets --start-file <uuid> and the GRILLO
 *      variables of the environment go (they come from the file); anything else on the command line is ignored.
 *      The exit code is Python's.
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

/* The install folder is the parent of the folder of python312.dll (sys.dllhandle). %ls: the start file's
 * arguments, or nothing. */
static const wchar_t STARTUP[] =
    L"import os, runpy, sys, _winapi\n"
    L"sys.path.insert(0, os.path.dirname(os.path.dirname(_winapi.GetModuleFileName(sys.dllhandle))))\n"
    L"sys.argv = ['grillo', '--core'%ls]\n"
    L"runpy.run_module('grillo', run_name='__main__', alter_sys=True)\n";

#define UUID_LENGTH 36

/* A uuid4 as Python's str(uuid.uuid4()) writes it: 8-4-4-4-12 lowercase hex digits, version 4, variant 8-b. The
 * same check as START_NAME in grillo/core_launch.py. Only such a text goes into STARTUP. */
static int valid_uuid(const wchar_t *text, size_t n)
{
    if (n != UUID_LENGTH)
        return 0;
    for (size_t i = 0; i < n; i++) {
        wchar_t c = text[i];
        if (i == 8 || i == 13 || i == 18 || i == 23) {
            if (c != L'-')
                return 0;
        } else if (!((c >= L'0' && c <= L'9') || (c >= L'a' && c <= L'f'))) {
            return 0;
        }
    }
    return text[14] == L'4' && (text[19] == L'8' || text[19] == L'9' || text[19] == L'a' || text[19] == L'b');
}

/* The command line without the program's name (wWinMain's), trimmed: a uuid4 or nothing. */
static int start_file_argument(const wchar_t *line, wchar_t *out, size_t size)
{
    out[0] = 0;
    if (!line)
        return 0;
    while (*line == L' ' || *line == L'\t')
        line++;
    size_t n = wcslen(line);
    while (n > 0 && (line[n - 1] == L' ' || line[n - 1] == L'\t'))
        n--;
    if (!valid_uuid(line, n))
        return 0;
    return _snwprintf_s(out, size, _TRUNCATE, L", '--start-file', '%.*ls'", (int)n, line) > 0;
}

/* The inherited variables that stay: none of them can name code to load, nor a protected folder. */
static const wchar_t *KEEP[] = {
    L"TEMP", L"TMP", L"USERPROFILE", L"USERNAME", L"USERDOMAIN", L"COMPUTERNAME", L"LOCALAPPDATA", L"APPDATA",
    L"HOMEDRIVE", L"HOMEPATH", L"NUMBER_OF_PROCESSORS", L"PROCESSOR_ARCHITECTURE", L"PROCESSOR_IDENTIFIER",
    L"PROCESSOR_LEVEL", L"PROCESSOR_REVISION", L"OS", L"BRLAPI_AUTH", NULL};

/* Grillo's own variables that the core and its modules read. Not GRILLO_SETTINGS, GRILLO_POLICIES (and their
 * 0.1.x names GRILLO_IMPOSTAZIONI, GRILLO_CRITERI): they are for the tests and would get around the machine's
 * policies. */
static const wchar_t *GRILLO[] = {
    L"GRILLO_CHANNEL", L"GRILLO_MUTE", L"GRILLO_MUTO", L"GRILLO_LANGUAGE", L"GRILLO_LANGUAGE_FROM_LAUNCHER",
    L"GRILLO_NOTICE", L"GRILLO_AVVISO", L"GRILLO_KEYS", L"GRILLO_JAWS", L"GRILLO_OVERLAY_THEME",
    L"GRILLO_OVERLAY_TEMA", L"GRILLO_RESTARTED", L"GRILLO_LOCAL_CHOICE", L"GRILLO_SCELTA_LOCALE", NULL};

/* The protected folders, recomputed from the registry (HKLM) and never inherited: the core looks for files
 * there (LibreOffice's UAccCOM.dll, policies.json in ProgramData), and so do the COM servers' REG_EXPAND_SZ. */
static const wchar_t WINDOWS_KEY[] = L"SOFTWARE\\Microsoft\\Windows\\CurrentVersion";
static const wchar_t PROFILES_KEY[] = L"SOFTWARE\\Microsoft\\Windows NT\\CurrentVersion\\ProfileList";
static const wchar_t *FOLDERS[][3] = {  /* variable, key, value */
    {L"ProgramFiles", WINDOWS_KEY, L"ProgramFilesDir"},
    {L"ProgramFiles(x86)", WINDOWS_KEY, L"ProgramFilesDir (x86)"},
    {L"ProgramW6432", WINDOWS_KEY, L"ProgramW6432Dir"},
    {L"CommonProgramFiles", WINDOWS_KEY, L"CommonFilesDir"},
    {L"CommonProgramFiles(x86)", WINDOWS_KEY, L"CommonFilesDir (x86)"},
    {L"CommonProgramW6432", WINDOWS_KEY, L"CommonW6432Dir"},
    {L"ProgramData", PROFILES_KEY, L"ProgramData"},
    {L"ALLUSERSPROFILE", PROFILES_KEY, L"ProgramData"},
    {L"PUBLIC", PROFILES_KEY, L"Public"},
};

typedef LSTATUS (WINAPI *RegGetValueFn)(HKEY, LPCWSTR, LPCWSTR, DWORD, LPDWORD, PVOID, LPDWORD);

static const wchar_t PATHEXT[] = L".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC";

static wchar_t name[32768];  /* the longest name Windows allows, with its end */

static int kept(const wchar_t *n)
{
    for (const wchar_t **k = KEEP; *k; k++)
        if (_wcsicmp(n, *k) == 0)
            return 1;
    for (const wchar_t **k = GRILLO; *k; k++)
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

/* %SystemDrive% becomes drive; any other %...% makes the value unusable (0). */
static int expand(const wchar_t *raw, const wchar_t *drive, wchar_t *out, size_t size)
{
    static const wchar_t SYSTEM_DRIVE[] = L"%SystemDrive%";
    size_t o = 0;
    for (const wchar_t *r = raw; *r;) {
        const wchar_t *piece = r;
        size_t n = 1;
        if (*r == L'%') {
            if (_wcsnicmp(r, SYSTEM_DRIVE, COUNT(SYSTEM_DRIVE) - 1) != 0)
                return 0;
            piece = drive;
            n = wcslen(drive);
            r += COUNT(SYSTEM_DRIVE) - 1;
        } else {
            r++;
        }
        if (o + n >= size)
            return 0;
        wmemcpy(out + o, piece, n);
        o += n;
    }
    out[o] = 0;
    return o > 0;
}

/* Sets the protected folders from HKLM; a value that is not there takes the variable away. */
static void set_folders(const wchar_t *drive)
{
    static wchar_t raw[LONG_PATH], out[LONG_PATH];
    HMODULE advapi = LoadLibraryExW(L"advapi32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    RegGetValueFn reg_get = advapi ? (RegGetValueFn)(void *)GetProcAddress(advapi, "RegGetValueW") : NULL;
    for (size_t i = 0; i < COUNT(FOLDERS); i++) {
        DWORD size = (DWORD)sizeof raw;
        if (reg_get && reg_get(HKEY_LOCAL_MACHINE, FOLDERS[i][1], FOLDERS[i][2],
                               RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ | RRF_NOEXPAND, NULL, raw, &size) == ERROR_SUCCESS
            && expand(raw, drive, out, COUNT(out)))
            SetEnvironmentVariableW(FOLDERS[i][0], out);
        else
            SetEnvironmentVariableW(FOLDERS[i][0], NULL);
    }
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)show;
    static wchar_t start[64], code[1024];
    static wchar_t exe[LONG_PATH], folder[LONG_PATH], install[LONG_PATH], nativo[LONG_PATH], path[LONG_PATH];
    static wchar_t windows[MAX_PATH], system[MAX_PATH], drive[3], comspec[MAX_PATH + 16], search[4 * MAX_PATH + LONG_PATH];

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
    if (windows[0] == 0 || windows[1] != L':')
        return 123;
    drive[0] = windows[0];
    drive[1] = L':';
    if (_snwprintf_s(comspec, COUNT(comspec), _TRUNCATE, L"%s\\cmd.exe", system) < 0 ||
        _snwprintf_s(search, COUNT(search), _TRUNCATE, L"%s;%s;%s\\Wbem;%s", system, windows, system, nativo) < 0)
        return 122;
    if (!close_environment() ||
        !SetEnvironmentVariableW(L"SystemRoot", windows) || !SetEnvironmentVariableW(L"windir", windows) ||
        !SetEnvironmentVariableW(L"COMSPEC", comspec) || !SetEnvironmentVariableW(L"PATH", search) ||
        !SetEnvironmentVariableW(L"PATHEXT", PATHEXT) || !SetEnvironmentVariableW(L"SystemDrive", drive))
        return 123;
    set_folders(drive);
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
    /* With a start file, every GRILLO variable comes from it: those of the user's own environment (HKCU\Environment,
     * which AppInfo passes on) go. The core does the same (core_launch.apply_start_file). */
    if (start_file_argument(command_line, start, COUNT(start)))
        for (const wchar_t **k = GRILLO; *k; k++)
            SetEnvironmentVariableW(*k, NULL);
    if (_snwprintf_s(code, COUNT(code), _TRUNCATE, STARTUP, start) < 0)
        return 122;
    wchar_t *argv[] = {exe, L"-I", L"-X", L"utf8", L"-c", code, NULL};
    return py_main(6, argv);
}
