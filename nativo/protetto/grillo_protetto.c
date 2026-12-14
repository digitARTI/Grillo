/* SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 *
 * grillo_protetto.exe: the program Windows starts for the assistive technology registered under
 * HKLM\SOFTWARE\Microsoft\Windows NT\CurrentVersion\Accessibility\ATs\grillo. It starts Grillo's secure copy
 * (grillo --secure-desktop) and nothing else. It lives in the install's python\ folder, next to python312.dll.
 *
 * Windows starts it as SYSTEM on the Winlogon desktop when a prompt (UAC) opens, and also in the user's session, as
 * the user, on the Default desktop: those starts must cost nothing. So, in this order:
 *   1. DLLs are looked for only in Windows (SetDefaultDllDirectories).
 *   2. Before anything else: the process must be SYSTEM (else 130) and the input desktop must be Winlogon (else 131).
 *      No file written, no window, no sound, Python not loaded.
 *   3. DLLs are looked for in this folder and in ..\nativo too (AddDllDirectory).
 *   4. A closed environment: only the variables in KEEP stay, none of Grillo's. SystemRoot, windir, SystemDrive,
 *      COMSPEC, PATH and PATHEXT are rebuilt from Windows, the protected folders (ProgramFiles, ProgramData...)
 *      from HKLM: never inherited. The user's folders are found again by Python (grillo/secure_desktop.py).
 *   5. The current folder is the install folder (the parent of this one).
 *   6. python312.dll is loaded by its full path, from this folder.
 *   7. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --secure-desktop.
 * Its own arguments (StartParams included) are ignored. The exit code is Python's (140-144: grillo/secure_desktop.py).
 * Exit codes of its own: 130 (not SYSTEM), 131 (the input desktop is not Winlogon), 120 (python312.dll does not
 * load), 121 (Py_Main missing), 122 (a path too long, or the install folder cannot be the current one), 123 (the
 * environment cannot be set).
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

typedef int (*PyMainFn)(int, wchar_t **);

#define LONG_PATH 4096
#define COUNT(a) (sizeof (a) / sizeof (a)[0])

#define NOT_SYSTEM 130
#define NOT_WINLOGON 131

/* The install folder is the parent of the folder of python312.dll (sys.dllhandle). */
static wchar_t STARTUP[] =
    L"import os, runpy, sys, _winapi\n"
    L"sys.path.insert(0, os.path.dirname(os.path.dirname(_winapi.GetModuleFileName(sys.dllhandle))))\n"
    L"sys.argv = ['grillo', '--secure-desktop']\n"
    L"runpy.run_module('grillo', run_name='__main__', alter_sys=True)\n";

/* The inherited variables that stay: none of them names a folder or code to load. */
static const wchar_t *KEEP[] = {
    L"COMPUTERNAME", L"NUMBER_OF_PROCESSORS", L"OS", L"PROCESSOR_ARCHITECTURE", L"PROCESSOR_IDENTIFIER",
    L"PROCESSOR_LEVEL", L"PROCESSOR_REVISION", NULL};

/* The protected folders, recomputed from the registry (HKLM) and never inherited, as in grillo_lettore.c. */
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

static const wchar_t PATHEXT[] = L".COM;.EXE;.BAT;.CMD;.VBS;.VBE;.JS;.JSE;.WSF;.WSH;.MSC";

static wchar_t name[32768];  /* the longest name Windows allows, with its end */

/* The process runs as LocalSystem (S-1-5-18). */
static int is_system(void)
{
    static BYTE buffer[sizeof (TOKEN_USER) + SECURITY_MAX_SID_SIZE];
    HANDLE token;
    DWORD size = 0;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &token))
        return 0;
    BOOL ok = GetTokenInformation(token, TokenUser, buffer, (DWORD)sizeof buffer, &size);
    CloseHandle(token);
    return ok && IsWellKnownSid(((TOKEN_USER *)buffer)->User.Sid, WinLocalSystemSid);
}

/* The desktop that receives the input is Winlogon, the secure desktop of the prompts. */
static int on_winlogon(void)
{
    static wchar_t desktop[256];
    DWORD size = 0;
    HDESK input = OpenInputDesktop(0, FALSE, DESKTOP_READOBJECTS);
    if (!input)
        return 0;
    BOOL ok = GetUserObjectInformationW(input, UOI_NAME, desktop, (DWORD)(sizeof desktop - sizeof desktop[0]), &size);
    CloseDesktop(input);
    return ok && _wcsicmp(desktop, L"Winlogon") == 0;
}

static int kept(const wchar_t *n)
{
    for (const wchar_t **k = KEEP; *k; k++)
        if (_wcsicmp(n, *k) == 0)
            return 1;
    return 0;
}

/* Removes every variable that is not kept, as close_environment in grillo_lettore.c. The "=C:"-style entries (each
 * drive's current folder) are not variables: they stay. */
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
        if (n >= COUNT(name)) {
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
    for (size_t i = 0; i < COUNT(FOLDERS); i++) {
        DWORD size = (DWORD)sizeof raw;
        if (RegGetValueW(HKEY_LOCAL_MACHINE, FOLDERS[i][1], FOLDERS[i][2],
                         RRF_RT_REG_SZ | RRF_RT_REG_EXPAND_SZ | RRF_NOEXPAND, NULL, raw, &size) == ERROR_SUCCESS
            && expand(raw, drive, out, COUNT(out)))
            SetEnvironmentVariableW(FOLDERS[i][0], out);
        else
            SetEnvironmentVariableW(FOLDERS[i][0], NULL);
    }
}

int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;  /* StartParams too: ignored */
    static wchar_t exe[LONG_PATH], folder[LONG_PATH], install[LONG_PATH], nativo[LONG_PATH], path[LONG_PATH];
    static wchar_t windows[MAX_PATH], system[MAX_PATH], drive[3], comspec[MAX_PATH + 16], search[4 * MAX_PATH + LONG_PATH];

    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    /* Every start in the user's session ends here, silently. */
    if (!is_system())
        return NOT_SYSTEM;
    if (!on_winlogon())
        return NOT_WINLOGON;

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
    wchar_t *argv[] = {exe, L"-I", L"-X", L"utf8", L"-c", STARTUP, NULL};
    return py_main(6, argv);
}
