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
 *   6. python312.dll must be in Program Files (ProgramFilesDir of HKLM), reached without links or junctions, and
 *      neither it nor any folder up to Program Files (included) may be changeable by a normal program of the user of
 *      the session (AccessCheck with his token from WTSQueryUserToken, Administrators for denying only, medium
 *      integrity, as elevation.trusted_file). Else 132, before any DLL of the install is loaded: the same rule as
 *      code_trusted in Python (143), which runs too late to protect python312.dll, vcruntime and the stdlib.
 *   7. python312.dll is loaded by its full path, from this folder.
 *   8. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --secure-desktop.
 * Its own arguments (StartParams included) are ignored. The exit code is Python's (140-144: grillo/secure_desktop.py).
 * Exit codes of its own: 130 (not SYSTEM), 131 (the input desktop is not Winlogon), 132 (python312.dll or its folders
 * can be changed by the user, or are not in Program Files), 120 (python312.dll does not load), 121 (Py_Main missing),
 * 122 (a path too long, or the install folder cannot be the current one), 123 (the environment cannot be set).
 *
 * Built with /DGRILLO_PROVA (compila.ps1 -Prova, never shipped) it does only step 6, on the file named by the
 * variable GRILLO_PROVA_FILE and with the token of its own process: tests/test_secure_launcher_windows.py.
 */
#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <wchar.h>

#ifdef GRILLO_PROVA
#pragma warning(disable : 4505)  /* the test build runs step 6 only: the other functions are left out */
#endif

typedef int (*PyMainFn)(int, wchar_t **);

#define LONG_PATH 4096
#define COUNT(a) (sizeof (a) / sizeof (a)[0])

#define NOT_SYSTEM 130
#define NOT_WINLOGON 131
#define USER_CAN_CHANGE 132

/* As elevation._WRITE and _DELETE_CHILD: the rights that let a program change a file or what a folder holds. */
#define CHANGE_RIGHTS (FILE_WRITE_DATA | FILE_APPEND_DATA | DELETE | WRITE_DAC | WRITE_OWNER)

typedef BOOL (WINAPI *QueryUserTokenFn)(ULONG, PHANDLE);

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

/* The primary token of the user signed in to this process's session (SYSTEM only), or NULL. wtsapi32.dll is not a
 * known DLL: it is loaded from System32 by name, never from this folder. */
static HANDLE session_user_token(void)
{
    DWORD session = 0;
    HANDLE token = NULL;
    if (!ProcessIdToSessionId(GetCurrentProcessId(), &session))
        return NULL;
    HMODULE wts = LoadLibraryExW(L"wtsapi32.dll", NULL, LOAD_LIBRARY_SEARCH_SYSTEM32);
    if (!wts)
        return NULL;
    QueryUserTokenFn query = (QueryUserTokenFn)(void *)GetProcAddress(wts, "WTSQueryUserToken");
    if (!query || !query(session, &token))
        token = NULL;
    return token;
}

/* An impersonation token like that of a normal program of the same user: base with Administrators (and local
 * administrator accounts) for denying only, no privileges, medium integrity. NULL on any error. */
static HANDLE medium_token(HANDLE base)
{
    BYTE admins[SECURITY_MAX_SID_SIZE], local_admins[SECURITY_MAX_SID_SIZE], medium[SECURITY_MAX_SID_SIZE];
    DWORD s1 = sizeof admins, s2 = sizeof local_admins, s3 = sizeof medium;
    HANDLE restricted = NULL, token = NULL;
    if (!CreateWellKnownSid(WinBuiltinAdministratorsSid, NULL, admins, &s1) ||
        !CreateWellKnownSid(WinLocalAccountAndAdministratorSid, NULL, local_admins, &s2) ||
        !CreateWellKnownSid(WinMediumLabelSid, NULL, medium, &s3))
        return NULL;
    SID_AND_ATTRIBUTES deny[2] = {{admins, 0}, {local_admins, 0}};
    if (!CreateRestrictedToken(base, DISABLE_MAX_PRIVILEGE, 2, deny, 0, NULL, 0, NULL, &restricted))
        return NULL;
    BOOL ok = DuplicateTokenEx(restricted, TOKEN_QUERY | TOKEN_IMPERSONATE | TOKEN_DUPLICATE | TOKEN_ADJUST_DEFAULT,
                               NULL, SecurityImpersonation, TokenImpersonation, &token);
    CloseHandle(restricted);
    if (!ok)
        return NULL;
    TOKEN_MANDATORY_LABEL label;
    label.Label.Sid = medium;
    label.Label.Attributes = SE_GROUP_INTEGRITY;
    if (!SetTokenInformation(token, TokenIntegrityLevel, &label, (DWORD)sizeof label + GetLengthSid(medium))) {
        CloseHandle(token);
        return NULL;
    }
    return token;
}

/* The rights Windows gives token on path (AccessCheck with MAXIMUM_ALLOWED: owner, groups, conditional ACEs and
 * labels included); all of them when anything fails, so that an error never passes for "protected". */
static DWORD granted(const wchar_t *path, HANDLE token)
{
    const SECURITY_INFORMATION what = OWNER_SECURITY_INFORMATION | GROUP_SECURITY_INFORMATION |
                                      DACL_SECURITY_INFORMATION | LABEL_SECURITY_INFORMATION;
    GENERIC_MAPPING mapping = {FILE_GENERIC_READ, FILE_GENERIC_WRITE, FILE_GENERIC_EXECUTE, FILE_ALL_ACCESS};
    static PRIVILEGE_SET privileges[8];
    DWORD needed = 0, size = (DWORD)sizeof privileges, rights = 0;
    BOOL status = FALSE;
    GetFileSecurityW(path, what, NULL, 0, &needed);
    if (!needed)
        return 0xFFFFFFFF;
    PSECURITY_DESCRIPTOR sd = HeapAlloc(GetProcessHeap(), 0, needed);
    if (!sd)
        return 0xFFFFFFFF;
    if (!GetFileSecurityW(path, what, sd, needed, &needed) ||
        !AccessCheck(sd, token, MAXIMUM_ALLOWED, &mapping, privileges, &size, &rights, &status))
        rights = 0xFFFFFFFF;
    else if (!status)
        rights = 0;
    HeapFree(GetProcessHeap(), 0, sd);
    return rights;
}

/* The final path of path (links and junctions followed), without the \\?\ that Windows puts in front; 0 for a path
 * that is not on a drive letter, or on any error. */
static int final_path(const wchar_t *path, wchar_t *out, DWORD size)
{
    HANDLE h = CreateFileW(path, FILE_READ_ATTRIBUTES, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE, NULL,
                           OPEN_EXISTING, FILE_FLAG_BACKUP_SEMANTICS, NULL);
    if (h == INVALID_HANDLE_VALUE)
        return 0;
    DWORD n = GetFinalPathNameByHandleW(h, out, size, FILE_NAME_NORMALIZED | VOLUME_NAME_DOS);
    CloseHandle(h);
    if (n < 7 || n >= size || wcsncmp(out, L"\\\\?\\", 4) != 0 || out[5] != L':' || out[6] != L'\\')
        return 0;
    wmemmove(out, out + 4, n - 4 + 1);
    return 1;
}

static int same_path(const wchar_t *a, const wchar_t *b)
{
    return CompareStringOrdinal(a, -1, b, -1, TRUE) == CSTR_EQUAL;
}

/* Step 6: dll is reached without links (its final path is the same), lies in program_files, and no folder from dll up
 * to program_files (included) gives a normal program of user (a primary token) a right to change it. 1: protected. */
static int protected_dll(const wchar_t *dll, const wchar_t *program_files, HANDLE user)
{
    static wchar_t real[LONG_PATH], root[LONG_PATH];
    if (!final_path(dll, real, (DWORD)COUNT(real)) || !same_path(real, dll))
        return 0;
    if (!final_path(program_files, root, (DWORD)COUNT(root)))
        return 0;
    size_t r = wcslen(root);
    if (r < 3 || wcslen(real) <= r + 1 || real[r] != L'\\' ||
        CompareStringOrdinal(real, (int)r, root, (int)r, TRUE) != CSTR_EQUAL)
        return 0;
    HANDLE token = medium_token(user);
    if (!token)
        return 0;
    int ok = 0;
    DWORD forbidden = CHANGE_RIGHTS;  /* the file; for the folders, also deleting what they hold */
    for (;;) {
        if (granted(real, token) & forbidden)
            break;
        if (wcslen(real) == r) {  /* Program Files itself, checked too */
            ok = 1;
            break;
        }
        wchar_t *slash = wcsrchr(real, L'\\');
        if (!slash)
            break;
        *slash = 0;
        forbidden = CHANGE_RIGHTS | FILE_DELETE_CHILD;
    }
    CloseHandle(token);
    return ok;
}

#ifdef GRILLO_PROVA
/* The test build: step 6 only, on GRILLO_PROVA_FILE, with the token of this process. */
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;
    static wchar_t file[LONG_PATH], windows[MAX_PATH], drive[3], program_files[LONG_PATH];
    HANDLE own = NULL;
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);
    DWORD n = GetEnvironmentVariableW(L"GRILLO_PROVA_FILE", file, (DWORD)COUNT(file));
    if (n == 0 || n >= COUNT(file))
        return 122;
    n = GetSystemWindowsDirectoryW(windows, (DWORD)COUNT(windows));
    if (n == 0 || n >= COUNT(windows) || windows[1] != L':')
        return 123;
    drive[0] = windows[0];
    drive[1] = L':';
    set_folders(drive);
    n = GetEnvironmentVariableW(L"ProgramFiles", program_files, (DWORD)COUNT(program_files));
    if (n == 0 || n >= COUNT(program_files))
        return USER_CAN_CHANGE;
    if (!OpenProcessToken(GetCurrentProcess(), TOKEN_DUPLICATE | TOKEN_QUERY, &own))
        return USER_CAN_CHANGE;
    int ok = protected_dll(file, program_files, own);
    CloseHandle(own);
    return ok ? 0 : USER_CAN_CHANGE;
}
#else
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
    /* Step 6: ProgramFiles was just set from HKLM (set_folders), never inherited. */
    static wchar_t program_files[LONG_PATH];
    n = GetEnvironmentVariableW(L"ProgramFiles", program_files, (DWORD)COUNT(program_files));
    HANDLE user = session_user_token();
    int safe = user && n > 0 && n < COUNT(program_files) && protected_dll(path, program_files, user);
    if (user)
        CloseHandle(user);
    if (!safe)
        return USER_CAN_CHANGE;
    HMODULE python = LoadLibraryExW(path, NULL, LOAD_LIBRARY_SEARCH_DLL_LOAD_DIR | LOAD_LIBRARY_SEARCH_DEFAULT_DIRS);
    if (!python)
        return 120;
    PyMainFn py_main = (PyMainFn)(void *)GetProcAddress(python, "Py_Main");
    if (!py_main)
        return 121;
    wchar_t *argv[] = {exe, L"-I", L"-X", L"utf8", L"-c", STARTUP, NULL};
    return py_main(6, argv);
}
#endif
