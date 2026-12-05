/*
 * grillo_nvdactl: ospita il servizio locale a cui parla nvdaControllerClient.dll e passa
 * al lettore di Grillo quello che le applicazioni dicono a NVDA.
 *
 * SPDX-License-Identifier: GPL-3.0-or-later
 * Copyright (C) 2026 digitARTI
 * Le interfacce (nvdaController.idl) sono di NV Access, LGPL 2.1.
 *
 * È un programma a parte, figlio del lettore, perché Windows lascia il nome del servizio al
 * processo che l'ha aperto finché quel processo vive: per lasciarlo a NVDA bisogna uscire.
 *
 * Verso il lettore, su standard output, una riga UTF-8 per volta:
 *     pronto                 il servizio è aperto
 *     errore <codice>        non è stato possibile aprirlo (1740: il nome è di un altro), poi esce
 *     testo<TAB><testo>      speakText
 *     ssml<TAB><ssml>        speakSsml
 *     braille<TAB><testo>    brailleMessage
 * Esce quando lo standard input si chiude (il lettore è uscito o caduto).
 */
#define _WIN32_WINNT 0x0A00
#include <windows.h>
#include <sddl.h>
#include <stdio.h>
#include <stdlib.h>
#include "servizio.h"

/* Manca nelle intestazioni di MinGW. */
RPC_STATUS RPC_ENTRY RpcServerRegisterIf3(RPC_IF_HANDLE, UUID *, RPC_MGR_EPV *, unsigned int, unsigned int,
                                          unsigned int, RPC_IF_CALLBACK_FN *, void *);

void __RPC_FAR *__RPC_USER MIDL_user_allocate(SIZE_T n) { return malloc(n); }
void __RPC_USER MIDL_user_free(void __RPC_FAR *p) { free(p); }

#define MASSIMO 20000 /* caratteri di un messaggio che si passano al lettore: il resto si butta qui */

static HANDLE uscita;
static CRITICAL_SECTION blocco;

/* Una riga verso il lettore. A capo e tabulazioni nel testo diventano spazi: una riga, un messaggio. */
static void riga(const char *tipo, const wchar_t *testo) {
    int n = 0, lung = 0, i, caratteri = 0;
    char *utf8 = NULL;
    DWORD scritti;
    if (testo) {
        /* Chi chiama non è fidato: si guarda solo l'inizio, qualunque sia la lunghezza. */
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
    /* Come NVDA: tutti, e le app nei contenitori. */
    if (!ConvertStringSecurityDescriptorToSecurityDescriptorW(L"D:(A;;GA;;;wd)(A;;GA;;;AC)", SDDL_REVISION_1, &psd, NULL))
        st = GetLastError();
    else
        st = RpcServerUseProtseqEpW((RPC_WSTR)L"ncalrpc", RPC_C_PROTSEQ_MAX_REQS_DEFAULT, (RPC_WSTR)nome, psd);
    interfacce[0] = nvdaController_NvdaController_v1_0_s_ifspec;
    interfacce[1] = nvdaController_NvdaController2_v1_0_s_ifspec;
    interfacce[2] = nvdaController_NvdaController3_v1_0_s_ifspec;
    /* Tenendo il blocco, «pronto» esce prima di qualunque messaggio: le interfacce ascoltano
       dal momento in cui sono registrate, e la prima riga deve essere la nostra. */
    EnterCriticalSection(&blocco);
    for (i = 0; st == RPC_S_OK && i < 3; i++)
        st = RpcServerRegisterIf3(interfacce[i], NULL, NULL, RPC_IF_AUTOLISTEN | RPC_IF_ALLOW_CALLBACKS_WITH_NO_AUTH,
                                  RPC_C_LISTEN_MAX_CALLS_DEFAULT, 0, NULL, psd);
    if (st != RPC_S_OK) {
        /* Anche 1740: il nome è di un altro processo (NVDA vero, un altro Grillo). Non si resta in mezzo. */
        snprintf(msg, sizeof(msg), "errore %ld", (long)st);
        riga(msg, NULL);
        LeaveCriticalSection(&blocco);
        return 1;
    }
    riga("pronto", NULL);
    LeaveCriticalSection(&blocco);
    while (ReadFile(ingresso, scarto, sizeof(scarto), &letti, NULL) && letti > 0)
        ;  /* si aspetta solo che il lettore chiuda */
    for (i = 0; i < 3; i++) RpcServerUnregisterIf(interfacce[i], NULL, 1);
    return 0;
}
