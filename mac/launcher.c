// SPDX-License-Identifier: GPL-3.0-or-later
// Copyright (C) 2026 digitARTI
// The program inside Grillo.app (built by tools/create_mac_app.py). Python and Grillo's code live outside the app, in
// the root (~/Library/Application Support/Grillo; GRILLO_ROOT only for the tests): this starts
// <root>/python/bin/python3.12 -m avvio with the arguments it got and stays alive as long as it, so macOS gives the
// permissions to Grillo.app. It starts it again when it exits with 75 (RESTART in avvio.py), and holds
// <root>/app.lock, with its PID, so that there is only one Grillo. What Python writes to stderr goes to
// <root>/logs/avvio.log; its stdout goes nowhere: the assistant prints there what is said to it and what it answers.
// GRILLO_LAUNCHER_FD tells Python the pipe where avvio.py says that from now on it speaks for itself (in_charge).
// GRILLO_LAUNCHER_QUIET=1 (tests): what stops Grillo is only written, not spoken nor shown.

#include <CoreFoundation/CoreFoundation.h>
#include <errno.h>
#include <fcntl.h>
#include <limits.h>
#include <signal.h>
#include <spawn.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/file.h>
#include <sys/stat.h>
#include <sys/wait.h>
#include <time.h>
#include <unistd.h>

extern char **environ;

// Compiled in, never read from the environment; only the tests give others.
#ifndef SAY
#define SAY "/usr/bin/say"
#endif
#ifndef OSASCRIPT
#define OSASCRIPT "/usr/bin/osascript"
#endif

#ifndef LOG_EVERY
#define LOG_EVERY 60  // seconds between two looks at the size of the log
#endif

#define RESTART 75
#define LOG_LIMIT (1024 * 1024)

static sigset_t waited;  // SIGTERM, SIGINT, SIGCHLD, SIGALRM: blocked, and taken one at a time with sigwait
static char older_log[PATH_MAX];  // where the log over LOG_LIMIT goes; empty: there is no log, stderr is not ours

static void nothing(int number) { (void)number; }  // a signal with a handler is never discarded while blocked

static void join(char *out, const char *folder, const char *name) {
    if (snprintf(out, PATH_MAX, "%s/%s", folder, name) >= PATH_MAX) exit(1);
}

// Start a program with no signal blocked and the usual dispositions; extra: more flags of posix_spawn.
// 0 if it could not be started.
static pid_t start(const char *path, char *const argv[], short extra) {
    posix_spawnattr_t attributes;
    sigset_t none;
    pid_t pid = 0;
    sigemptyset(&none);
    posix_spawnattr_init(&attributes);
    posix_spawnattr_setsigmask(&attributes, &none);
    posix_spawnattr_setsigdefault(&attributes, &waited);
    posix_spawnattr_setflags(&attributes, POSIX_SPAWN_SETSIGMASK | POSIX_SPAWN_SETSIGDEF | extra);
    int error = posix_spawn(&pid, path, NULL, &attributes, argv, environ);
    posix_spawnattr_destroy(&attributes);
    if (error != 0) {
        fprintf(stderr, "Grillo: cannot start %s: %s\n", path, strerror(error));
        return 0;
    }
    return pid;
}

static int italian(void) {
    CFArrayRef languages = CFLocaleCopyPreferredLanguages();
    int found = languages && CFArrayGetCount(languages) > 0 &&
                CFStringHasPrefix(CFArrayGetValueAtIndex(languages, 0), CFSTR("it"));
    if (languages) CFRelease(languages);
    return found;
}

// Why Grillo cannot start, said aloud and in a window, in the Mac's language (only English and Italian: the catalog of
// grillo/ may not be there). The sentences hold no double quote and no backslash: they go into an AppleScript.
// stay: wait for the voice and the window. Without it they go on by themselves, in sessions of their own so that they
// outlive the app, and this process can end at once: app.lock (O_CLOEXEC, they do not get it) is let go.
static int say_why(const char *english, const char *italian_text, int stay) {
    const char *text = italian() ? italian_text : english;
    fprintf(stderr, "%s\n", text);
    fflush(stderr);
    const char *quiet = getenv("GRILLO_LAUNCHER_QUIET");
    if (quiet && strcmp(quiet, "1") == 0) return 1;
    if (stay) {
        signal(SIGTERM, SIG_DFL);  // while the window is open a request to quit ends this program
        signal(SIGINT, SIG_DFL);
        signal(SIGCHLD, SIG_DFL);
        alarm(0);
        sigprocmask(SIG_UNBLOCK, &waited, NULL);
    }
    char script[640];
    snprintf(script, sizeof script,
             "display dialog \"%s\" with title \"Grillo\" buttons {\"OK\"} default button \"OK\" with icon caution",
             text);
    char *say[] = {SAY, (char *)text, NULL};
    char *dialog[] = {OSASCRIPT, "-e", script, NULL};
    short alone = stay ? 0 : POSIX_SPAWN_SETSID;
    start(say[0], say, alone);
    start(dialog[0], dialog, alone);
    while (stay && (wait(NULL) > 0 || errno == EINTR)) {
    }
    return 1;
}

static int not_installed(void) {
    return say_why("Grillo is not installed completely. Run the install command again.",
                   "Grillo non è installato completamente. Esegui di nuovo il comando di installazione.", 1);
}

// Python was killed, by a crash for example, or ended with an error before avvio.py could speak (a file of Python is
// missing): nothing of Grillo is left to say it. Nothing is waited for: the sentence says to open Grillo again, which
// does nothing while this process is there.
static void stopped(void) {
    say_why("Grillo stopped because of an error. Turn on VoiceOver with Command F5, then open Grillo again from "
            "the Applications folder. If it stops again, run the install command again.",
            "Grillo si è fermato per un errore. Attiva VoiceOver con Comando F5, poi apri di nuovo Grillo dalla "
            "cartella Applicazioni. Se si ferma ancora, esegui di nuovo il comando di installazione.", 0);
}

// The root or its lock cannot be used: the folder of another user, permissions, a full disk.
static int cannot_start(void) {
    return say_why("Grillo cannot start: it cannot use its folder, Library, Application Support, Grillo.",
                   "Grillo non può partire: non riesce a usare la sua cartella, Libreria, Application Support, Grillo.", 1);
}

// Over 1 MB the newest part of the log is set aside and the log starts again. Every process of Grillo has it open to
// append, so it is emptied, not renamed: they go on writing at its start.
static void trim_log(void) {
    struct stat status;
    if (!*older_log || fstat(STDERR_FILENO, &status) != 0 || status.st_size <= LOG_LIMIT) return;
    int older = open(older_log, O_WRONLY | O_CREAT | O_TRUNC | O_CLOEXEC, 0600);
    if (older >= 0) {
        char part[8192];
        ssize_t got;
        for (off_t at = status.st_size - LOG_LIMIT; at < status.st_size; at += got) {
            size_t left = (size_t)(status.st_size - at);
            got = pread(STDERR_FILENO, part, left < sizeof part ? left : sizeof part, at);
            if (got <= 0 || write(older, part, (size_t)got) != got) break;
        }
        close(older);
    }
    ftruncate(STDERR_FILENO, 0);  // also if it could not be set aside: a full disk must not fill further
}

// Python's stderr to <root>/logs/avvio.log, its stdout to nowhere.
static void open_log(const char *root) {
    char folder[PATH_MAX], path[PATH_MAX];
    int nowhere = open("/dev/null", O_WRONLY | O_CLOEXEC);
    if (nowhere >= 0) {
        dup2(nowhere, STDOUT_FILENO);
        close(nowhere);
    }
    join(folder, root, "logs");
    mkdir(folder, 0700);
    join(path, folder, "avvio.log");
    int log = open(path, O_RDWR | O_APPEND | O_CREAT | O_CLOEXEC, 0600);
    if (log < 0) return;  // Grillo starts even without a log
    dup2(log, STDERR_FILENO);
    close(log);
    join(older_log, folder, "avvio.log.1");
    trim_log();
}

// The pipe on which avvio.py says that it is in charge of what is said. Its writing end goes to Python, which finds
// its number in GRILLO_LAUNCHER_FD. 0 if it cannot be made: then a Python that ends with an error is not said.
static int open_pipe(int ends[2]) {
    char number[16];
    if (pipe(ends) != 0) return 0;
    fcntl(ends[0], F_SETFD, FD_CLOEXEC);
    fcntl(ends[0], F_SETFL, O_NONBLOCK);
    snprintf(number, sizeof number, "%d", ends[1]);
    setenv("GRILLO_LAUNCHER_FD", number, 1);
    return 1;
}

static double now(void) {
    struct timespec t;
    clock_gettime(CLOCK_MONOTONIC, &t);
    return t.tv_sec + t.tv_nsec / 1e9;
}

// SIGTERM or SIGINT arrived while nothing was there to receive it; 0 if none.
static int asked_to_stop(void) {
    sigset_t pending;
    sigpending(&pending);
    if (sigismember(&pending, SIGTERM)) return SIGTERM;
    if (sigismember(&pending, SIGINT)) return SIGINT;
    return 0;
}

int main(int argc, char *argv[]) {
    // 0, 1 and 2 must be taken, or the lock or the log would get one of them.
    int fd;
    do fd = open("/dev/null", O_RDWR);
    while (fd >= 0 && fd <= STDERR_FILENO);
    if (fd > STDERR_FILENO) close(fd);

    sigemptyset(&waited);
    sigaddset(&waited, SIGTERM);
    sigaddset(&waited, SIGINT);
    sigaddset(&waited, SIGCHLD);
    sigaddset(&waited, SIGALRM);
    sigprocmask(SIG_BLOCK, &waited, NULL);
    signal(SIGTERM, nothing);
    signal(SIGINT, nothing);
    signal(SIGCHLD, nothing);
    signal(SIGALRM, nothing);

    char root[PATH_MAX];
    const char *chosen = getenv("GRILLO_ROOT");
    if (chosen && *chosen) {
        if (snprintf(root, sizeof root, "%s", chosen) >= (int)sizeof root) return 1;
    } else {
        const char *home = getenv("HOME");
        join(root, home ? home : "", "Library/Application Support/Grillo");
    }
    if (chdir(root) != 0) {
        if (errno == ENOENT) return not_installed();
        fprintf(stderr, "Grillo: cannot enter %s: %s\n", root, strerror(errno));
        return cannot_start();
    }

    // Before anything else is touched: one Grillo only. The lock stays until this process ends; O_CLOEXEC keeps
    // Python, and what it leaves running, from holding it.
    char path[PATH_MAX];
    join(path, root, "app.lock");
    int lock = open(path, O_RDWR | O_CREAT | O_CLOEXEC, 0600);
    if (lock < 0) {
        fprintf(stderr, "Grillo: cannot open %s: %s\n", path, strerror(errno));
        return cannot_start();
    }
    if (flock(lock, LOCK_EX | LOCK_NB) != 0) {
        if (errno == EWOULDBLOCK) return 0;  // Grillo is already on
        fprintf(stderr, "Grillo: cannot lock %s: %s\n", path, strerror(errno));
        return cannot_start();
    }
    if (ftruncate(lock, 0) != 0 || dprintf(lock, "%d\n", (int)getpid()) < 0)
        fprintf(stderr, "Grillo: cannot write %s: %s\n", path, strerror(errno));

    open_log(root);

    char python[PATH_MAX];
    join(python, root, "python/bin/python3.12");
    // -E -s, as every start on Windows: no PYTHONPATH & co., no libraries of the user (~/.local) before the package's.
    // The children of Grillo get them from the supervisor.
    char **command = calloc((size_t)argc + 5, sizeof *command);
    if (!command) return 1;
    command[0] = python;
    command[1] = "-E";
    command[2] = "-s";
    command[3] = "-m";
    command[4] = "avvio";
    for (int i = 1; i < argc; i++) command[i + 4] = argv[i];

    for (;;) {
        int stop = asked_to_stop();
        if (stop) return 128 + stop;
        double started = now();
        int installed = access(python, X_OK) == 0 && access("avvio.py", R_OK) == 0;  // the cwd is the root
        int ends[2], piped = installed && open_pipe(ends);
        pid_t child = installed ? start(python, command, 0) : 0;
        if (piped) close(ends[1]);
        if (child == 0) return not_installed();
        alarm(LOG_EVERY);

        int status = 0, number;
        for (;;) {
            if (sigwait(&waited, &number) != 0) continue;
            if (number == SIGCHLD) {
                if (waitpid(child, &status, WNOHANG) == child) break;
            } else if (number == SIGALRM) {
                trim_log();
                alarm(LOG_EVERY);
            } else {
                stop = number;
                kill(child, number);  // not yet waited for, so the PID is still its own
            }
        }
        char byte;
        int in_charge = !piped || read(ends[0], &byte, 1) == 1;
        if (piped) close(ends[0]);
        int asked = stop || asked_to_stop();  // a request to quit, forwarded or not, needs no words
        if (WIFSIGNALED(status)) {
            number = WTERMSIG(status);
            if (!asked && number != SIGTERM && number != SIGINT) stopped();
            return 128 + number;
        }
        if (WEXITSTATUS(status) != RESTART) {
            if (WEXITSTATUS(status) != 0 && !in_charge && !asked) stopped();
            return WEXITSTATUS(status);
        }
        if (stop) return 128 + stop;  // it was asked to quit: no restart
        while (now() - started < 1.0 && !asked_to_stop()) usleep(50000);  // at most one start a second
    }
}
