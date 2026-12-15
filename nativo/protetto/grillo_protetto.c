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
 *   3. After step 6 (the folders proven admin-only first): DLLs are looked for in this folder and in ..\nativo too
 *      (AddDllDirectory), and PATH gets ..\nativo.
 *   4. A closed environment: only the variables in KEEP stay, none of Grillo's. SystemRoot, windir, SystemDrive,
 *      COMSPEC, PATH (System32 only until step 3) and PATHEXT are rebuilt from Windows, the protected folders
 *      (ProgramFiles, ProgramData...) from HKLM: never inherited. The user's folders are found again by Python
 *      (grillo/secure_desktop.py).
 *   5. The current folder is the install folder (the parent of this one).
 *   6. The code loaded as SYSTEM (protected_install: python312.dll, python\Lib, Lib\site-packages, python\DLLs,
 *      grillo, grillo\__main__.py; python3.dll, vcruntime140*.dll and nativo when there) must be in Program Files
 *      (ProgramFilesDir of HKLM), reached without links or junctions, and each of them and every folder up to
 *      Program Files (included) must be admin-only: owned by SYSTEM, Administrators or TrustedInstaller, with a
 *      DACL in which no ACE lets anyone else change them or what they hold (admin_only; on folders inherit-only ACEs
 *      count, but for CREATOR OWNER). Files below those folders are not checked one by one: only an administrator
 *      can change them. No user token: the SYSTEM token Windows gives an assistive technology has no
 *      SeTcbPrivilege, so WTSQueryUserToken fails there. Else 132, before any DLL of the install is loaded: the
 *      same rule as code_trusted in Python (143, elevation.admin_only), which runs too late to protect
 *      python312.dll, vcruntime and the stdlib.
 *   7. python312.dll is loaded by its full path, from this folder.
 *   8. Py_Main runs -I -X utf8 -c STARTUP: the install folder first in sys.path, sys.argv = grillo --secure-desktop.
 * Its own arguments (StartParams included) are ignored. The exit code is Python's (140-144: grillo/secure_desktop.py).
 * Exit codes of its own: 130 (not SYSTEM), 131 (the input desktop is not Winlogon), 132 (the code of step 6 or one of
 * its folders is not admin-only, or is not in Program Files), 120 (python312.dll does not load), 121 (Py_Main missing),
 * 122 (a path too long, or the install folder cannot be the current one), 123 (the environment cannot be set).
 *
 * Built with /DGRILLO_PROVA (compila.ps1 -Prova, never shipped) it does only step 6, on the install named by
 * GRILLO_PROVA_INSTALL or on the file or folder named by GRILLO_PROVA_FILE, with Program Files from HKLM or, if set,
 * from GRILLO_PROVA_ROOT (a folder of the test's): tests/test_secure_launcher_windows.py.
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

/* As elevation._CHANGE (FILE_DELETE_CHILD too, on a folder): the rights that change a file or a folder. */
#define CHANGE_RIGHTS \
    (FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_WRITE_EA | FILE_WRITE_ATTRIBUTES | DELETE | WRITE_DAC | WRITE_OWNER)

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

/* SYSTEM, Administrators or TrustedInstaller (S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464), as
 * elevation._ADMIN_SIDS. */
static int admin_sid(PSID sid)
{
    static SID_IDENTIFIER_AUTHORITY nt = SECURITY_NT_AUTHORITY;
    PSID trusted_installer = NULL;
    if (IsWellKnownSid(sid, WinLocalSystemSid) || IsWellKnownSid(sid, WinBuiltinAdministratorsSid))
        return 1;
    if (!AllocateAndInitializeSid(&nt, 6, 80, 956008885u, 3418522649u, 1831038044u, 1853292631u, 2271478464u, 0, 0,
                                  &trusted_installer))
        return 0;
    int same = EqualSid(sid, trusted_installer);
    FreeSid(trusted_installer);
    return same;
}

/* As elevation.entry_can_change: whether one ACE could let someone other than the three change the object (a folder:
 * also delete what it holds, or what it hands down to what it holds). Deny ACEs and the label only take away. On a
 * folder an inherit-only ACE is judged as one that applies (Users:(CI)(IO)(M) makes Lib and site-packages modifiable),
 * except an inherit-only CREATOR OWNER (whoever creates: only an administrator, in an admin-only folder); on a file it
 * applies to nothing. Any other allow-type ACE with a change right counts whoever it names; CREATOR OWNER and OWNER
 * RIGHTS otherwise always count; an unknown type, or an ACE that cannot be read, counts. */
static int entry_can_change(const ACE_HEADER *ace, int folder)
{
    GENERIC_MAPPING mapping = {FILE_GENERIC_READ, FILE_GENERIC_WRITE, FILE_GENERIC_EXECUTE, FILE_ALL_ACCESS};
    DWORD forbidden = CHANGE_RIGHTS | (folder ? FILE_DELETE_CHILD : 0);
    if (ace->AceSize < sizeof (ACE_HEADER) + sizeof (ACCESS_MASK))
        return 1;
    int inherit_only = (ace->AceFlags & INHERIT_ONLY_ACE) != 0;
    if (inherit_only && !folder)  /* on a file it applies to nothing */
        return 0;
    DWORD mask = ((const ACCESS_ALLOWED_ACE *)ace)->Mask;  /* every ACE type has its mask right after the header */
    MapGenericMask(&mask, &mapping);
    switch (ace->AceType) {
    case ACCESS_DENIED_ACE_TYPE:
    case ACCESS_DENIED_OBJECT_ACE_TYPE:
    case ACCESS_DENIED_CALLBACK_ACE_TYPE:
    case ACCESS_DENIED_CALLBACK_OBJECT_ACE_TYPE:
    case SYSTEM_MANDATORY_LABEL_ACE_TYPE:
        return 0;
    case ACCESS_ALLOWED_ACE_TYPE: {
        PSID sid = (PSID)&((const ACCESS_ALLOWED_ACE *)ace)->SidStart;
        if (ace->AceSize < 16 || !IsValidSid(sid) || GetLengthSid(sid) > (DWORD)ace->AceSize - 8)
            return 1;
        if (IsWellKnownSid(sid, WinCreatorOwnerSid))  /* inherit-only: whoever creates, an administrator here */
            return !inherit_only;
        if (IsWellKnownSid(sid, WinCreatorOwnerRightsSid))
            return 1;
        return (mask & forbidden) && !admin_sid(sid);
    }
    case ACCESS_ALLOWED_COMPOUND_ACE_TYPE:
    case ACCESS_ALLOWED_OBJECT_ACE_TYPE:
    case ACCESS_ALLOWED_CALLBACK_ACE_TYPE:
    case ACCESS_ALLOWED_CALLBACK_OBJECT_ACE_TYPE:
        return (mask & forbidden) != 0;
    default:
        return 1;
    }
}

/* path is owned by one of the three and has a DACL in which no ACE that applies lets anyone else change it. Any error
 * (the security cannot be read, a NULL DACL): 0. */
static int admin_only(const wchar_t *path, int folder)
{
    const SECURITY_INFORMATION what = OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION;
    DWORD needed = 0;
    GetFileSecurityW(path, what, NULL, 0, &needed);
    if (!needed)
        return 0;
    PSECURITY_DESCRIPTOR sd = HeapAlloc(GetProcessHeap(), 0, needed);
    if (!sd)
        return 0;
    PSID owner = NULL;
    PACL dacl = NULL;
    BOOL present = FALSE, defaulted = FALSE;
    ACL_SIZE_INFORMATION info;
    int ok = 0;
    if (GetFileSecurityW(path, what, sd, needed, &needed) &&
        GetSecurityDescriptorOwner(sd, &owner, &defaulted) && owner && IsValidSid(owner) && admin_sid(owner) &&
        GetSecurityDescriptorDacl(sd, &present, &dacl, &defaulted) && present && dacl &&
        GetAclInformation(dacl, &info, (DWORD)sizeof info, AclSizeInformation)) {
        ok = 1;
        for (DWORD i = 0; ok && i < info.AceCount; i++) {
            void *ace = NULL;
            if (!GetAce(dacl, i, &ace) || entry_can_change((const ACE_HEADER *)ace, folder))
                ok = 0;
        }
    }
    HeapFree(GetProcessHeap(), 0, sd);
    return ok;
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

/* path (a file or a folder) is reached without links (its final path is the same), lies in program_files (or is it),
 * and it and every folder from it up to program_files (included) are admin-only (admin_only). 1: protected. */
static int protected_path(const wchar_t *path, const wchar_t *program_files)
{
    static wchar_t real[LONG_PATH], root[LONG_PATH];
    if (!final_path(path, real, (DWORD)COUNT(real)) || !same_path(real, path))
        return 0;
    if (!final_path(program_files, root, (DWORD)COUNT(root)))
        return 0;
    size_t r = wcslen(root);
    if (r < 3 || wcslen(real) < r || (wcslen(real) > r && real[r] != L'\\') ||
        CompareStringOrdinal(real, (int)r, root, (int)r, TRUE) != CSTR_EQUAL)
        return 0;
    DWORD attributes = GetFileAttributesW(real);
    if (attributes == INVALID_FILE_ATTRIBUTES)
        return 0;
    for (int folder = (attributes & FILE_ATTRIBUTE_DIRECTORY) != 0;; folder = 1) {
        if (!admin_only(real, folder))
            return 0;
        if (wcslen(real) == r)  /* Program Files itself, checked too */
            return 1;
        wchar_t *slash = wcsrchr(real, L'\\');
        if (!slash)
            return 0;
        *slash = 0;
    }
}

/* 1: there, 0: not there, -1: cannot tell (which fails, as any error). */
static int present(const wchar_t *path)
{
    if (GetFileAttributesW(path) != INVALID_FILE_ATTRIBUTES)
        return 1;
    DWORD error = GetLastError();
    return error == ERROR_FILE_NOT_FOUND || error == ERROR_PATH_NOT_FOUND ? 0 : -1;
}

/* Step 6 on the whole install: the code loaded as SYSTEM. In python (this folder, python312.dll's): python312.dll, Lib,
 * Lib\site-packages and DLLs always, python3.dll and the vcruntime DLLs when there; in install: grillo and
 * grillo\__main__.py always, nativo when there. As secure_desktop.CODE_REQUIRED / CODE_OPTIONAL. Files below these
 * folders are not checked one by one: in an admin-only folder (inherit-only ACEs included) only an administrator can
 * change them. 1: protected. */
static int protected_install(const wchar_t *python, const wchar_t *install, const wchar_t *program_files)
{
    /* {NULL: in python, "": in install; the name} */
    static const wchar_t *REQUIRED_PARTS[][2] = {{NULL, L"python312.dll"}, {NULL, L"Lib"},
                                                 {NULL, L"Lib\\site-packages"}, {NULL, L"DLLs"}, {L"", L"grillo"},
                                                 {L"", L"grillo\\__main__.py"}};
    static const wchar_t *OPTIONAL_PARTS[][2] = {{NULL, L"python3.dll"}, {NULL, L"vcruntime140.dll"},
                                                 {NULL, L"vcruntime140_1.dll"}, {L"", L"nativo"}};
    static wchar_t path[LONG_PATH];
    for (size_t i = 0; i < COUNT(REQUIRED_PARTS) + COUNT(OPTIONAL_PARTS); i++) {
        int required = i < COUNT(REQUIRED_PARTS);
        const wchar_t *const *part = required ? REQUIRED_PARTS[i] : OPTIONAL_PARTS[i - COUNT(REQUIRED_PARTS)];
        if (_snwprintf_s(path, COUNT(path), _TRUNCATE, L"%s\\%s", part[0] ? install : python, part[1]) < 0)
            return 0;
        int there = present(path);
        if (there < 0 || (required && !there))
            return 0;
        if (there && !protected_path(path, program_files))
            return 0;
    }
    return 1;
}

#ifdef GRILLO_PROVA
/* The test build: step 6 only. On the install named by GRILLO_PROVA_INSTALL (its python folder), or else on the file
 * or folder named by GRILLO_PROVA_FILE; Program Files from HKLM, or GRILLO_PROVA_ROOT if set. */
int WINAPI wWinMain(HINSTANCE instance, HINSTANCE previous, PWSTR command_line, int show)
{
    (void)instance; (void)previous; (void)command_line; (void)show;
    static wchar_t file[LONG_PATH], install[LONG_PATH], python[LONG_PATH], windows[MAX_PATH], drive[3];
    static wchar_t program_files[LONG_PATH];
    SetDefaultDllDirectories(LOAD_LIBRARY_SEARCH_SYSTEM32);
    DWORD whole = GetEnvironmentVariableW(L"GRILLO_PROVA_INSTALL", install, (DWORD)COUNT(install));
    DWORD n = GetEnvironmentVariableW(L"GRILLO_PROVA_FILE", file, (DWORD)COUNT(file));
    if (whole >= COUNT(install) || n >= COUNT(file) || (whole == 0 && n == 0))
        return 122;
    if (whole && _snwprintf_s(python, COUNT(python), _TRUNCATE, L"%s\\python", install) < 0)
        return 122;
    n = GetSystemWindowsDirectoryW(windows, (DWORD)COUNT(windows));
    if (n == 0 || n >= COUNT(windows) || windows[1] != L':')
        return 123;
    drive[0] = windows[0];
    drive[1] = L':';
    set_folders(drive);
    n = GetEnvironmentVariableW(L"GRILLO_PROVA_ROOT", program_files, (DWORD)COUNT(program_files));
    if (n == 0)
        n = GetEnvironmentVariableW(L"ProgramFiles", program_files, (DWORD)COUNT(program_files));
    if (n == 0 || n >= COUNT(program_files))
        return USER_CAN_CHANGE;
    if (whole)
        return protected_install(python, install, program_files) ? 0 : USER_CAN_CHANGE;
    return protected_path(file, program_files) ? 0 : USER_CAN_CHANGE;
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
        !SetEnvironmentVariableW(L"COMSPEC", comspec) || !SetEnvironmentVariableW(L"PATH", system) ||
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
    if (n == 0 || n >= COUNT(program_files) || !protected_install(folder, install, program_files))
        return USER_CAN_CHANGE;
    /* Step 3, only now that this folder and nativo are proven admin-only: DLLs there, and nativo in PATH. */
    AddDllDirectory(folder);
    AddDllDirectory(nativo);  /* fails harmlessly if the folder is not there */
    if (!SetEnvironmentVariableW(L"PATH", search))
        return 123;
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
