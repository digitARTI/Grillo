/*
 * grillo_nvdactl: hosts the local service that nvdaControllerClient.dll talks to and passes
 * to Grillo's reader what applications say to NVDA.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 * The interfaces (nvdaController.idl) are by NV Access, LGPL 2.1.
 *
 * It is a separate program, a child of the reader, because Windows leaves the name of the service to the
 * process that opened it for as long as that process lives: to leave it to NVDA, it must exit.
 *
 * To the reader, on standard output, one UTF-8 line at a time:
 *     pronto                 the service is open
 *     errore <code>          it could not be opened (1740: the name belongs to another process), then it exits
 *     testo<TAB><text>       speakText
 *     ssml<TAB><ssml>        speakSsml
 *     braille<TAB><text>     brailleMessage
 * It exits when standard input closes (the reader has exited or crashed).
 */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <sddl.h>
#include <stdio.h>
#include <stdlib.h>
#include "servizio.h"

/* Missing from the MinGW headers. */
RPC_STATUS RPC_ENTRY RpcServerRegisterIf3(RPC_IF_HANDLE, UUID *, RPC_MGR_EPV *, unsigned int, unsigned int,
                                          unsigned int, RPC_IF_CALLBACK_FN *, void *);

void __RPC_FAR *__RPC_USER MIDL_user_allocate(SIZE_T n) { return malloc(n); }
void __RPC_USER MIDL_user_free(void __RPC_FAR *p) { free(p); }

#define MASSIMO 20000 /* characters of a message passed to the reader: the rest is dropped here */

static HANDLE uscita;
static CRITICAL_SECTION blocco;

/* A line to the reader. Line breaks and tabs in the text become spaces: one line, one message. */
static void riga(const char *tipo, const wchar_t *testo) {
    int n = 0, lung = 0, i, caratteri = 0;
    char *utf8 = NULL;
    DWORD scritti;
    if (testo) {
        /* The caller is not trusted: only the beginning is looked at, whatever the length. */
        while (caratteri < MASSIMO && testo[caratteri]) caratteri++;
        if (caratteri > 0) n = WideCharToMultiByte(CP_UTF8, 0, testo, caratteri, NULL, 0, NULL, NULL);
        if (n > 0 && (utf8 = malloc(n)) != NULL) {
            lung = WideCharToMultiByte(CP_UTF8, 0, testo, caratteri, utf8, n, NULL, NULL);
            for (i = 0; i < lung; i++)
                if (utf8[i] == '\n' || utf8[i] == '\r' || utf8[i] == '\t' || utf8[i] == 0) utf8[i] = ' ';
        }
    }
    EnterCriticalSection(&blocco);
    WriteFile(uscita, tipo, (DWORD)strlen(tipo), &scritti, NULL);
    if (utf8) {
        WriteFile(uscita, "\t", 1, &scritti, NULL);
        WriteFile(uscita, utf8, (DWORD)lung, &scritti, NULL);
    }
    WriteFile(uscita, "\n", 1, &scritti, NULL);
    LeaveCriticalSection(&blocco);
    free(utf8);
}

error_status_t __stdcall nvdaController_testIfRunning(void) { return ERROR_SUCCESS; }
error_status_t __stdcall nvdaController_speakText(const wchar_t *text) { riga("testo", text ? text : L""); return ERROR_SUCCESS; }
error_status_t __stdcall nvdaController_cancelSpeech(void) { return ERROR_SUCCESS; }
error_status_t __stdcall nvdaController_brailleMessage(const wchar_t *message) { riga("braille", message ? message : L""); return ERROR_SUCCESS; }
error_status_t __stdcall nvdaController_getProcessId(unsigned long *pid) { if (pid) *pid = GetCurrentProcessId(); return ERROR_SUCCESS; }
error_status_t __stdcall nvdaController_speakSsml(const wchar_t *ssml, const SYMBOL_LEVEL livello,
                                                  const SPEECH_PRIORITY priorita, const boolean asincrono) {
    (void)livello; (void)priorita; (void)asincrono;
    riga("ssml", ssml ? ssml : L"");
    return ERROR_SUCCESS;
}
error_status_t __stdcall nvdaController_isSpeaking(boolean *speaking) { if (speaking) *speaking = 0; return ERROR_CALL_NOT_IMPLEMENTED; }

int main(void) {
    wchar_t desktop[256] = L"", nome[320];
    char msg[48];
    DWORD sessione = 0, letti;
    PSECURITY_DESCRIPTOR psd = NULL;
    RPC_STATUS st;
    RPC_IF_HANDLE interfacce[3];
    HANDLE ingresso = GetStdHandle(STD_INPUT_HANDLE);
    char scarto[64];
    int i;

    uscita = GetStdHandle(STD_OUTPUT_HANDLE);
    InitializeCriticalSection(&blocco);
    ProcessIdToSessionId(GetCurrentProcessId(), &sessione);
    GetUserObjectInformationW(GetThreadDesktop(GetCurrentThreadId()), UOI_NAME, desktop, sizeof(desktop), NULL);
    swprintf(nome, 320, L"NvdaCtlr.%lu.%ls", sessione, desktop);
    /* As NVDA: everyone, and the apps in containers. */
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(L"D:(A;;GA;;;wd)(A;;GA;;;AC)", SDDL_REVISION_1, &psd, NULL))
        st = GetLastError();
    else
        st = RpcServerUseProtseqEpW((RPC_WSTR)L"ncalrpc", RPC_C_PROTSEQ_MAX_REQS_DEFAULT, (RPC_WSTR)nome, psd);
    interfacce[0] = nvdaController_NvdaController_v1_0_s_ifspec;
    interfacce[1] = nvdaController_NvdaController2_v1_0_s_ifspec;
    interfacce[2] = nvdaController_NvdaController3_v1_0_s_ifspec;
    /* By holding the lock, "pronto" goes out before any message: the interfaces listen
       from the moment they are registered, and the first line must be ours. */
    EnterCriticalSection(&blocco);
    for (i = 0; st == RPC_S_OK && i < 3; i++)
        st = RpcServerRegisterIf3(interfacce[i], NULL, NULL, RPC_IF_AUTOLISTEN | RPC_IF_ALLOW_CALLBACKS_WITH_NO_AUTH,
                                  RPC_C_LISTEN_MAX_CALLS_DEFAULT, 0, NULL, psd);
    if (st != RPC_S_OK) {
        /* 1740 too: the name belongs to another process (the real NVDA, another Grillo). It does not stay in the way. */
        snprintf(msg, sizeof(msg), "errore %ld", (long)st);
        riga(msg, NULL);
        LeaveCriticalSection(&blocco);
        return 1;
    }
    riga("pronto", NULL);
    LeaveCriticalSection(&blocco);
    while (ReadFile(ingresso, scarto, sizeof(scarto), &letti, NULL) && letti > 0)
        ;  /* it only waits for the reader to close */
    for (i = 0; i < 3; i++) RpcServerUnregisterIf(interfacce[i], NULL, 1);
    return 0;
}
