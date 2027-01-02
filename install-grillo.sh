#!/bin/bash
# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright (C) 2026 digitARTI
# Installs, updates and removes Grillo on a Mac. Only what every Mac has: bash 3.2, curl, /usr/bin/openssl, tar,
# codesign, plutil, lockf, lsof, ditto. It never uses sudo.
#
#   curl -fsSL https://github.com/digitARTI/Grillo/releases/latest/download/install-grillo.sh | bash
#   ... | bash -s -- --uninstall           remove Grillo, keep the settings
#   ... | bash -s -- --uninstall --purge   remove the settings too, and forget the permissions
#   install-grillo.sh --from DIR --open    Grillo plus U: DIR is a package that Grillo has already verified
#
# Exit codes: 0 done, 1 error, 2 signature not valid, 3 Grillo does not close.
#
# For the tests only: GRILLO_INSTALL_URL (where the releases are, instead of GitHub) and GRILLO_APPS (the folder of
# Grillo.app). Another address cannot make this script install anything we did not sign: the package is checked with
# the key below wherever it comes from, and who can set this environment can run any command already.
#
# Everything is in functions, and the last line calls main inside braces: cut in the middle of the download, curl
# piped into bash runs nothing.
#
# shellcheck disable=SC2015  # "a && b || fail": failing is meant when either a or b fails, and it ends the script

# The public key that checks the packages and the SHA-1 of the certificate that signs Grillo.app. Both change together.
# BEGIN GRILLO KEY
GRILLO_KEY='-----BEGIN PUBLIC KEY-----
MIIBIjANBgkqhkiG9w0BAQEFAAOCAQ8AMIIBCgKCAQEA8koOgoeRVDspCJW5mTPY
ADCkty++RJrV+nLF9HWC2u9Lru9fq7wxAg+SSMQvAFrUN8wNxt55O6KokpwNQBkq
57zrnOj3MpNfsNWB3lK0gkubCQ2fPGQgVsC8aSdSmUP5QhrrkUUqyiNzatE/Hgd8
KF5nF/BB5HLKe/DLXSlR8HV9vh9K6Kb5dYqENsMznb1F+KFd9b4/v3ykLVDkTk4d
uZ18PChcOARgi9fEQn81DiExHXGfVgs78yUtDfS2Twj3W+6x9d5z32PbJYWTaGjG
9zHK7A6D0p8ZSh7+DHHUQjxBIG1RlToN1iAVdCEwSVwEtXbpUVkSYVqJruK+DYXM
CwIDAQAB
-----END PUBLIC KEY-----'
GRILLO_CERT='c6a2ab39f28b31366380e4bc04a1ae5402703fc1'
# END GRILLO KEY
DEVELOPMENT_CERT='6667e8c480e28f80e219839d084094091863ba0a'  # its private key was deleted: nobody can sign with it

IDENTIFIER='it.digitarti.grillo'
RELEASES='https://github.com/digitARTI/Grillo/releases'
MINIMUM_MACOS=13
CLOSE_WAIT=30                                    # seconds Grillo has to close
LATE_WAIT=30                                     # with --open, seconds more for one that did not, to open it again
OPEN_TRIES=10                                    # one a second: macOS may refuse an app that has just quit
LAUNCH_WAIT=5                                    # seconds, after open, for the app to show that it is on
SYSTEM_APPS='/Applications'
# What an install swaps in the root
ITEMS='python grillo nativo avvio.py mac-app.json LICENSE THIRD_PARTY.md licenses'
# The state of the updates of the grillo/ being replaced (grillo/aggiorna.py), set aside with it: left there, the next
# start would apply a waiting update over the new grillo/, or go back from it to the one before
STATE='aggiornamenti/pronto.json aggiornamenti/in_prova.json grillo.vecchia grillo.guasta'
# What an uninstall removes: the program, and what its runs leave behind (with the reader.heartbeat.* files)
INSTALLED='python grillo nativo grillo.vecchia grillo.guasta avvio.py mac-app.json LICENSE THIRD_PARTY.md licenses aggiornamenti app.lock __pycache__ grillo.lock reader.lock'
OLD_APP='.Grillo.app.grillo-old'                 # beside Grillo.app while it is replaced
NEW_APP='.Grillo.app.grillo-new'

ITALIAN=0 WORK='' STAGE='' APPS='' CREATED_ROOT=0 INSTALL_HOLDER='' APP_HOLDER=''
OPEN=0 CLOSED=0 BROKEN=0                         # --open was asked; this run has closed Grillo; files not put back

tell() {  # English, Italian: one line, plain sentences a speech synthesiser reads well
    local text=$1
    [ "$ITALIAN" = 1 ] && text=$2
    printf '%s\n' "$text" 2>/dev/null || :  # a closed pipe must not stop an install halfway
}

speak() {  # English, Italian: with --open nobody reads the output, so it is also said aloud
    local text=$1
    [ "$ITALIAN" = 1 ] && text=$2
    tell "$1" "$2"
    say "$text" >/dev/null 2>&1 || :
}

fail() {  # exit code, English, Italian
    tell "$2" "$3"
    exit "$1"
}

speaks_italian() {
    local first
    first=$(defaults read -g AppleLanguages 2>/dev/null | sed -n 2p | tr -d ' "(),')
    case $first in it*) return 0 ;; esac
    return 1
}

# --- locks -----------------------------------------------------------------------------------------------------------
# macOS has no flock(1); lockf(1) takes the same lock as flock(2), which Grillo and its launcher use.

cannot_lock() {
    fail 1 "I cannot use a lock file of Grillo. Check the free space and the permissions of the folder Library, Application Support, Grillo." \
        "Non riesco a usare un file di blocco di Grillo. Controlla lo spazio libero e i permessi della cartella Libreria, Application Support, Grillo."
}

held() {  # whether another process holds the lock of the file
    [ -e "$1" ] || return 1
    lockf -s -n -k -t 0 "$1" /usr/bin/true >/dev/null 2>&1
    case $? in
        75) return 0 ;;          # EX_TEMPFAIL: locked
        0 | 69) return 1 ;;      # free, or gone in the meantime
        *) cannot_lock ;;
    esac
}

holder_of() {  # the PID written in the lock file, only if that process has the file open
    local pid='' rest=''
    { read -r pid rest < "$1"; } 2>/dev/null || :
    case $pid in '' | *[!0-9]*) return 1 ;; esac
    [ -n "$(lsof -a -p "$pid" -t -- "$1" 2>/dev/null)" ] || return 1
    printf '%s\n' "$pid"
}

# Takes the lock and keeps it until release(), or until this script ends even if it is killed: a small shell holds
# it while the flag file is there and this script is alive. Sets HOLDER. $1 lock, $2 flag, $3 -k to keep the file,
# $4 the seconds to wait for it. Returns 1 if another process holds it, 2 if it cannot be taken for another reason.
hold() {
    { : > "$2"; } 2>/dev/null || return 2
    # If this script is killed, the small shell also removes its temporary folder.
    # shellcheck disable=SC2016,SC2086  # $1, $2 and $3 of the text belong to the inner shell; $3 here is -k or nothing
    lockf -s $3 -t "${4:-0}" "$1" /bin/bash -c 'echo held > "$1" || exit 74
        while [ -e "$1" ] && kill -0 "$2" 2>/dev/null; do sleep 0.2; done
        kill -0 "$2" 2>/dev/null || rm -rf "$3"' \
        grillo-lock "$2" "$$" "$WORK" </dev/null >/dev/null 2>&1 &
    HOLDER=$!
    while :; do
        [ -s "$2" ] && return 0
        kill -0 "$HOLDER" 2>/dev/null || break
        sleep 0.05
    done
    [ -s "$2" ] && return 0
    wait "$HOLDER" 2>/dev/null
    [ $? = 75 ] && return 1
    return 2
}

release() {  # the flag file, the PID of hold()
    rm -f "$1"
    wait "$2" 2>/dev/null
}

# --- closing Grillo --------------------------------------------------------------------------------------------------
# app.lock is the launcher of Grillo.app, which passes SIGTERM on to Grillo. grillo.lock, in the settings folder, is
# Grillo itself: run from the source code, or left on by a launcher that was killed.

own_lock() {  # as grillo/instance.py finds it
    printf '%s\n' "${APPDATA:-$SUPPORT}/Grillo/grillo.lock"
}

close_grillo() {  # 0 when neither lock is held, 1 after CLOSE_WAIT seconds
    local lock own pid signalled=' ' end=$((SECONDS + CLOSE_WAIT))
    own=$(own_lock)
    while :; do
        if held "$ROOT/app.lock"; then
            lock="$ROOT/app.lock"
        elif held "$own"; then
            lock=$own
        else
            return 0
        fi
        if pid=$(holder_of "$lock"); then
            case $signalled in
                *" $pid "*) ;;
                *)
                    [ "$signalled" = ' ' ] && tell "Closing Grillo." "Chiudo Grillo."
                    CLOSED=1
                    kill -TERM "$pid" 2>/dev/null
                    signalled="$signalled$pid "
                    ;;
            esac
        fi
        [ "$SECONDS" -ge "$end" ] && return 1
        sleep 0.5
    done
}

# Closes Grillo and keeps the launcher's lock, so that no Grillo starts while the files move.
stop_grillo() {
    local tries=0
    while [ "$tries" -lt 3 ]; do
        close_grillo || break
        [ -d "$ROOT" ] || return 0
        hold "$ROOT/app.lock" "$WORK/app" -k
        case $? in
            0)
                APP_HOLDER=$HOLDER
                return 0
                ;;
            1) tries=$((tries + 1)) ;;  # someone opened Grillo in between
            *) cannot_lock ;;
        esac
    done
    fail 3 "Grillo does not close, so nothing was changed. Close it from its menu and run the command again." \
        "Grillo non si chiude, quindi non ho cambiato niente. Chiudilo dal suo menu ed esegui di nuovo il comando."
}

let_go() {  # the launcher's lock
    [ -n "$APP_HOLDER" ] && release "$WORK/app" "$APP_HOLDER"
    APP_HOLDER=''
}

# --- the app ---------------------------------------------------------------------------------------------------------

plist_value() {  # key, file (a property list or JSON)
    plutil -extract "$1" raw -o - "$2" 2>/dev/null
}

ours() {  # whether this is Grillo.app, by its identifier
    [ "$(plist_value CFBundleIdentifier "$1/Contents/Info.plist")" = "$IDENTIFIER" ]
}

signed() {  # whether the app is whole and signed with our certificate
    codesign --verify --strict -R="identifier \"$IDENTIFIER\" and certificate leaf = H\"$GRILLO_CERT\"" "$1" \
        >/dev/null 2>&1
}

app_version() {
    plist_value CFBundleVersion "$1/Contents/Info.plist"
}

usable() {  # a folder where Grillo.app can go: writable, and no other program of that name in it
    [ -w "$1" ] || return 1
    [ -e "$1/Grillo.app" ] || return 0
    [ -w "$1/Grillo.app" ] && ours "$1/Grillo.app"
}

choose_apps() {  # sets APPS: where Grillo is already, otherwise /Applications, otherwise ~/Applications
    if [ -n "${GRILLO_APPS:-}" ]; then
        APPS=$GRILLO_APPS
    elif usable "$SYSTEM_APPS" && { ours "$SYSTEM_APPS/Grillo.app" || ! ours "$HOME/Applications/Grillo.app"; }; then
        APPS=$SYSTEM_APPS
    else
        APPS="$HOME/Applications"
    fi
    mkdir -p "$APPS" 2>/dev/null
    if [ -e "$APPS/Grillo.app" ] && ! ours "$APPS/Grillo.app"; then
        fail 1 "Another program called Grillo is in the Applications folder. Move it, then run the command again." \
            "Nella cartella Applicazioni c'è un altro programma che si chiama Grillo. Spostalo ed esegui di nuovo il comando."
    fi
}

app_dirs() {  # where Grillo.app may be, one per line
    if [ -n "${GRILLO_APPS:-}" ]; then
        printf '%s\n' "$GRILLO_APPS"
    else
        printf '%s\n' "$SYSTEM_APPS" "$HOME/Applications"
    fi
}

# --- opening Grillo again (--open) ------------------------------------------------------------------------------------

launched() {  # whether the app's launcher comes up: it writes its PID in app.lock. held would take the lock from it.
    local end=$((SECONDS + LAUNCH_WAIT))
    until holder_of "$ROOT/app.lock" >/dev/null; do
        [ "$SECONDS" -ge "$end" ] && return 1
        sleep 0.2
    done
}

open_app() {  # 0 once Grillo.app is on: a yes from open alone does not say it
    local try=1
    until open "$APPS/Grillo.app" >/dev/null 2>&1 && launched; do
        [ "$try" -ge "$OPEN_TRIES" ] && return 1
        try=$((try + 1))
        sleep 1
    done
}

# shellcheck disable=SC2329  # the EXIT trap calls it, through cleanup
grillo_on() {  # in a subshell: a lock that cannot be used does not end the script here
    (held "$ROOT/app.lock" || held "$(own_lock)") >/dev/null 2>&1
}

# A failed run with --open (Grillo plus U) must not leave the person without Grillo and without a word.
# shellcheck disable=SC2329  # the EXIT trap calls it, through cleanup
after_failure() {  # the exit code
    local end
    if [ "$BROKEN" = 1 ]; then  # opening it could start half of one version and half of another
        speak "I could not put Grillo back as it was. Open Terminal and run the Grillo install command again." \
            "Non sono riuscito a rimettere Grillo com'era. Apri Terminale ed esegui di nuovo il comando di installazione di Grillo."
        return
    fi
    [ "$CLOSED" = 1 ] || return 0  # this run did not close Grillo: it is still the one that was there
    if [ "$1" = 3 ]; then  # it may still close: open asks nothing of one that is on, so wait for it
        end=$((SECONDS + LATE_WAIT))
        while grillo_on && [ "$SECONDS" -lt "$end" ]; do
            sleep 0.5
        done
        if grillo_on || ! open_app; then
            speak "Grillo did not close, so the new version was not installed. If you no longer hear it, open Grillo from the Applications folder." \
                "Grillo non si è chiuso, quindi la versione nuova non è installata. Se non lo senti più, apri Grillo dalla cartella Applicazioni."
        fi
    else
        open_app || speak "The new Grillo was not installed, and I could not open Grillo again. Open Grillo from the Applications folder." \
            "Il Grillo nuovo non è installato, e non sono riuscito a riaprire Grillo. Apri Grillo dalla cartella Applicazioni."
    fi
}

# --- an install interrupted between two renames ----------------------------------------------------------------------
# STAGE/swapping is written before the first rename (it holds the folder of the app) and STAGE/done after the last:
# with the first and not the second, what was there goes back: what was moved to STAGE/old returns, and what
# STAGE/absent names, which was not there, is removed.

unfinished() {
    [ -f "$1/swapping" ] && [ ! -f "$1/done" ]
}

was_absent() {
    grep -qxF -- "$2" "$1/absent" 2>/dev/null
}

exchange() {  # two folders change places in one step; whether it did is for exchanged to say
    "$ROOT/python/bin/python3.12" -I -S -B -c '
import ctypes, os, sys
RENAME_SWAP = 2
ctypes.CDLL(None).renamex_np(os.fsencode(sys.argv[1]), os.fsencode(sys.argv[2]), RENAME_SWAP)' "$1" "$2" >/dev/null 2>&1
}

exchanged() {  # the folder of the install, that of the apps: whether NEW_APP is now the app of before
    [ -s "$1/app" ] && [ "$(stat -f %i "$2/$NEW_APP" 2>/dev/null)" = "$(cat "$1/app")" ]
}

put_back() {  # the folder of the interrupted install
    local item apps
    for item in $ITEMS $STATE; do
        if [ -e "$1/old/$item" ]; then
            rm -rf "${ROOT:?}/$item" && mv "$1/old/$item" "$ROOT/$item" || return 1
        elif was_absent "$1" "$item"; then
            rm -rf "${ROOT:?}/$item" || return 1
        fi
    done
    apps=$(cat "$1/swapping") || return 1
    if [ -n "$apps" ]; then
        if exchanged "$1" "$apps"; then
            exchange "$apps/$NEW_APP" "$apps/Grillo.app"
            if exchanged "$1" "$apps"; then
                rm -rf "${apps:?}/Grillo.app" && mv "$apps/$NEW_APP" "$apps/Grillo.app" || return 1
            fi
        elif [ -e "$apps/$OLD_APP" ]; then
            rm -rf "${apps:?}/Grillo.app" && mv "$apps/$OLD_APP" "$apps/Grillo.app" || return 1
        elif was_absent "$1" app && ours "$apps/Grillo.app"; then
            rm -rf "${apps:?}/Grillo.app" || return 1
        fi
    fi
    # Removing needs no space: the journal is closed even on a full disk
    { : > "$1/done"; } 2>/dev/null || rm -f "$1/swapping"
}

# What a run that was killed left behind. An unfinished swap is undone only with Grillo closed ($1 = closed).
settle() {
    local left dir
    for left in "$SUPPORT"/.grillo-install.*; do
        [ -d "$left" ] && [ "$left" != "$STAGE" ] || continue
        if unfinished "$left"; then
            [ "$1" = closed ] || continue
            if ! put_back "$left"; then
                BROKEN=1
                fail 1 "An earlier install did not finish and I could not undo it." \
                    "Un'installazione precedente non è finita e non sono riuscito ad annullarla."
            fi
        fi
        rm -rf "$left"
    done
    [ "$1" = closed ] || return 0
    while IFS= read -r dir; do
        [ -e "$dir/$NEW_APP" ] && rm -rf "${dir:?}/$NEW_APP"
        [ -e "$dir/$OLD_APP" ] || continue
        if [ -e "$dir/Grillo.app" ]; then
            rm -rf "${dir:?}/$OLD_APP"
        else
            mv "$dir/$OLD_APP" "$dir/Grillo.app" || { BROKEN=1; cannot_write; }
        fi
    done <<EOF
$(app_dirs)
EOF
}

# shellcheck disable=SC2329  # the EXIT trap calls it
cleanup() {
    local status=$?
    trap '' INT TERM HUP
    if [ -n "$STAGE" ]; then
        if ! unfinished "$STAGE" || put_back "$STAGE"; then
            rm -rf "$STAGE"
        else
            BROKEN=1
            tell "I could not put everything back. Run the command again." \
                "Non sono riuscito a rimettere tutto com'era. Esegui di nuovo il comando."
        fi
    fi
    [ -n "$APPS" ] && [ -n "$APP_HOLDER" ] && rm -rf "${APPS:?}/$NEW_APP"
    let_go
    if [ -n "$INSTALL_HOLDER" ]; then
        release "$WORK/install" "$INSTALL_HOLDER"
        if [ "$CREATED_ROOT" = 1 ] && [ ! -e "$ROOT/mac-app.json" ]; then  # nothing was installed: leave nothing
            rm -f "$ROOT/app.lock"
            rmdir "$ROOT" 2>/dev/null
        fi
    fi
    [ -n "$WORK" ] && rm -rf "$WORK"
    # Last, with the locks let go: the Grillo that opens must not find this run still at work
    if [ "$status" != 0 ] && [ "$OPEN" = 1 ]; then
        after_failure "$status"
    fi
}

one_at_a_time() {  # the lock file goes away with the lock
    # two seconds: the small shell of a run that was just killed takes a moment to let go
    hold "$ROOT/install.lock" "$WORK/install" '' 2
    case $? in
        0) INSTALL_HOLDER=$HOLDER ;;
        1) fail 1 "Another Grillo installation is running. Wait for it to finish." \
            "C'è un'altra installazione di Grillo in corso. Aspetta che finisca." ;;
        *) cannot_lock ;;
    esac
}

# --- the package -----------------------------------------------------------------------------------------------------

version_of() {  # grillo/version.py
    sed -n 's/^VERSION = "\([0-9][0-9]*\.[0-9][0-9]*\.[0-9][0-9]*\)".*/\1/p' "$1" 2>/dev/null | head -n 1
}

newer() {  # whether version $1 is newer than $2
    local i a b
    local -a one two
    IFS=. read -r -a one <<< "$1"
    IFS=. read -r -a two <<< "$2"
    for i in 0 1 2; do
        a=$((10#${one[i]:-0})) b=$((10#${two[i]:-0}))
        [ "$a" -gt "$b" ] && return 0
        [ "$a" -lt "$b" ] && return 1
    done
    return 1
}

fetch() {  # curl, quiet, over HTTPS only unless the tests point elsewhere
    local protocols='=https'
    [ -n "${GRILLO_INSTALL_URL:-}" ] && protocols='=https,http,file'
    curl -fsSL --proto "$protocols" --proto-redir "$protocols" --connect-timeout 30 --speed-limit 100 \
        --speed-time 60 "$@" 2>/dev/null
}

no_download() {
    fail 1 "The download did not work. Check the Internet connection and the free space, then run the command again." \
        "Lo scaricamento non è riuscito. Controlla la connessione a Internet e lo spazio libero, poi riprova il comando."
}

# The latest release (releases/latest leads to releases/tag/vX.Y.Z; for a file address it is a file that holds the
# tag), then its package and signature into STAGE. Sets VERSION.
download() {
    local base=${GRILLO_INSTALL_URL:-$RELEASES} address tag name size
    base=${base%/}
    [ -n "${GRILLO_INSTALL_URL:-}" ] && tell "Downloading from the address in GRILLO_INSTALL_URL, not from GitHub." \
        "Scarico dall'indirizzo scritto in GRILLO_INSTALL_URL, non da GitHub."
    address=$(fetch -o "$STAGE/latest" -w '%{url_effective}' "$base/latest") || no_download
    case $address in
        */tag/v*) tag=${address##*/tag/} ;;
        *) tag=$(head -c 40 "$STAGE/latest" | tr -d '\r\n ') ;;
    esac
    [[ $tag =~ ^v[0-9]+\.[0-9]+\.[0-9]+$ ]] || no_download
    VERSION=${tag#v}
    name="Grillo-mac-$ARCH-$VERSION.tar.gz"
    size=$(fetch -I "$base/download/$tag/$name" | tr -d '\r' |
        awk 'tolower($1) == "content-length:" { n = $2 } END { if (n > 0) printf "%d", (n + 500000) / 1000000 }')
    if [ -n "$size" ] && [ "$size" != 0 ]; then
        tell "Downloading Grillo, about $size megabytes." "Scarico Grillo, circa $size megabyte."
    else
        tell "Downloading Grillo." "Scarico Grillo."
    fi
    fetch -o "$STAGE/package.tar.gz" "$base/download/$tag/$name" || no_download
    fetch -o "$STAGE/package.sig" "$base/download/$tag/$name.sig" || no_download
}

bad_signature() {
    fail 2 "The signature of the package is not valid, so nothing was installed." \
        "La firma del pacchetto non è valida, quindi non ho installato niente."
}

bad_package() {
    fail 1 "The package is damaged or incomplete, so nothing was installed." \
        "Il pacchetto è danneggiato o incompleto, quindi non ho installato niente."
}

check_links() {  # no link in the folder leads out of it
    local inside link target full
    inside=$(cd "$1" && pwd -P) || return 1
    find "$1" -type l > "$WORK/links" || return 1
    while IFS= read -r link; do
        target=$(readlink "$link")
        case $target in /*) return 1 ;; esac
        if [ -e "$link" ]; then
            full=$(readlink -f "$link") || return 1
            case $full in "$inside"/*) ;; *) return 1 ;; esac
        else
            case "/$target/" in */../*) return 1 ;; esac
        fi
    done < "$WORK/links"
}

unpack() {  # the verified package into STAGE/new
    tar -tzf "$STAGE/package.tar.gz" > "$WORK/names" 2>/dev/null || bad_package
    grep -Eq '^/|(^|/)\.\.(/|$)' "$WORK/names"
    [ $? = 1 ] || bad_package  # 1: no such name; an error of grep refuses too
    tell "Unpacking." "Apro il pacchetto."
    # The braces keep quiet also what the shell says of a tar stopped by a signal
    { tar -xzf "$STAGE/package.tar.gz" -C "$STAGE/new"; } 2>/dev/null || fail 1 \
        "I could not unpack Grillo. Check the free space on the disk, then run the command again." \
        "Non sono riuscito ad aprire il pacchetto. Controlla lo spazio libero sul disco, poi riprova il comando."
    rm -f "$STAGE/package.tar.gz"
}

copy_from() {  # --from: the folder Grillo verified, into STAGE/new
    local item
    for item in $ITEMS Grillo.app; do
        [ -e "$1/$item" ] || bad_package
        ditto "$1/$item" "$STAGE/new/$item" 2>/dev/null || fail 1 \
            "I could not copy Grillo. Check the free space on the disk." \
            "Non sono riuscito a copiare Grillo. Controlla lo spazio libero sul disco."
    done
}

check_package() {  # STAGE/new is a package of this Mac; VERSION, if set, is the one its name said
    local new="$STAGE/new" found
    check_links "$new" || bad_package
    [ -x "$new/python/bin/python3.12" ] && [ -f "$new/avvio.py" ] && [ -f "$new/mac-app.json" ] &&
        [ -f "$new/nativo/liblouis/liblouis.dylib" ] && [ -f "$new/LICENSE" ] &&
        [ -f "$new/THIRD_PARTY.md" ] && [ -d "$new/licenses" ] &&
        ours "$new/Grillo.app" || bad_package
    [ "$(plist_value arch "$new/mac-app.json")" = "$ARCH" ] || bad_package
    found=$(version_of "$new/grillo/version.py")
    [ -n "$found" ] || bad_package
    [ -z "$VERSION" ] || [ "$found" = "$VERSION" ] || bad_package
    VERSION=$found
    signed "$new/Grillo.app" || bad_signature
}

# --- install ---------------------------------------------------------------------------------------------------------

cannot_write() {  # the EXIT trap puts back what was already moved
    if [ -n "$STAGE" ] && unfinished "$STAGE"; then
        fail 1 "I could not write the new files, so I put things back. Check the free space and try again." \
            "Non sono riuscito a scrivere i file nuovi, quindi rimetto tutto com'era. Controlla lo spazio libero e riprova."
    fi
    fail 1 "I could not write the new files, so nothing was changed. Check the free space and try again." \
        "Non sono riuscito a scrivere i file nuovi, quindi non ho cambiato niente. Controlla lo spazio libero e riprova."
}

note_absent() {  # before a rename puts in its place something that was not there
    { printf '%s\n' "$1" >> "$STAGE/absent"; } 2>/dev/null || cannot_write
}

swap() {  # the new files take the place of the old ones; sets SHOWN, the version now installed
    local new="$STAGE/new" items=$ITEMS item here base package_base replace_app=1
    SHOWN=$VERSION
    here=$(version_of "$ROOT/grillo/version.py")
    if [ -n "$here" ] && [ -x "$ROOT/python/bin/python3.12" ] && newer "$here" "$VERSION"; then
        SHOWN=$here
        base=$(plist_value base_mac "$ROOT/mac-app.json")
        package_base=$(plist_value base_mac "$new/mac-app.json")
        if [ "${base:-0}" -gt "${package_base:-0}" ]; then
            items=''                             # its libraries are newer too
        else
            # Grillo plus U brought a newer grillo/
            items='python nativo avvio.py mac-app.json LICENSE THIRD_PARTY.md licenses'
        fi
        tell "A newer Grillo, version $here, is already installed: I keep it." \
            "C'è già un Grillo più nuovo, la versione $here: lo tengo."
    fi
    choose_apps
    # The app does not change without a reason: macOS ties the permissions to it
    if ours "$APPS/Grillo.app" && signed "$APPS/Grillo.app" &&
        [ "$(app_version "$APPS/Grillo.app")" -ge "$(app_version "$new/Grillo.app")" ] 2>/dev/null; then
        replace_app=0
    else
        ditto "$new/Grillo.app" "$APPS/$NEW_APP" 2>/dev/null || cannot_write
    fi

    mkdir "$STAGE/old" && printf '%s\n' "$APPS" > "$STAGE/swapping" || cannot_write
    case " $items " in
        *' grillo '*)  # before grillo/ changes: the new one never meets the state of the old one
            mkdir "$STAGE/old/aggiornamenti" || cannot_write
            for item in $STATE; do
                [ -e "$ROOT/$item" ] || continue
                mv "$ROOT/$item" "$STAGE/old/$item" || cannot_write
            done
            ;;
    esac
    for item in $items; do
        if [ -e "$ROOT/$item" ]; then
            mv "$ROOT/$item" "$STAGE/old/$item" || cannot_write
        else
            note_absent "$item"
        fi
        mv "$new/$item" "$ROOT/$item" || cannot_write
        : # after-rename "$item"
    done
    if [ "$replace_app" = 1 ]; then
        if [ -e "$APPS/Grillo.app" ]; then
            # In one step: if the power goes, there is always a Grillo.app that says at the next login what is missing
            { stat -f %i "$APPS/Grillo.app" > "$STAGE/app"; } 2>/dev/null || cannot_write
            exchange "$APPS/$NEW_APP" "$APPS/Grillo.app"
            : # after-exchange
            if ! exchanged "$STAGE" "$APPS"; then  # a disk that cannot do it
                mv "$APPS/Grillo.app" "$APPS/$OLD_APP" || cannot_write
            fi
        else
            note_absent app
        fi
        if [ ! -e "$APPS/Grillo.app" ]; then
            mv "$APPS/$NEW_APP" "$APPS/Grillo.app" || cannot_write  # no exchange
        fi
    fi
    signed "$APPS/Grillo.app" || fail 2 "The installed app does not pass the signature check: I put things back." \
        "L'app installata non passa il controllo della firma: rimetto tutto com'era."
    { : > "$STAGE/done"; } 2>/dev/null || cannot_write
    rm -rf "${APPS:?}/$OLD_APP" "${APPS:?}/$NEW_APP"
}

install_grillo() {  # $1: the folder of --from, or nothing; $2: 1 for --open
    local from=$1
    [ -d "$ROOT" ] || CREATED_ROOT=1
    mkdir -p "$ROOT" 2>/dev/null || cannot_write
    one_at_a_time
    hold "$ROOT/app.lock" "$WORK/app" -k
    case $? in
        0)  # Grillo is not on: an unfinished install is undone at once
            APP_HOLDER=$HOLDER
            held "$(own_lock)" || settle closed
            let_go
            ;;
        1) ;;
        *) cannot_lock ;;
    esac
    settle open
    STAGE=$(mktemp -d "$SUPPORT/.grillo-install.XXXXXX") && mkdir "$STAGE/new" || cannot_write
    VERSION=''
    if [ -n "$from" ]; then
        copy_from "$from"
    else
        download
        { printf '%s\n' "$GRILLO_KEY" > "$WORK/key.pem"; } 2>/dev/null || cannot_write
        /usr/bin/openssl dgst -sha256 -verify "$WORK/key.pem" -signature "$STAGE/package.sig" \
            "$STAGE/package.tar.gz" >/dev/null 2>&1 || bad_signature
        unpack
    fi
    check_package
    choose_apps  # what stops an install must stop it before Grillo is closed
    stop_grillo
    settle closed
    tell "Installing." "Installo."
    swap
    let_go

    tell "Grillo $SHOWN is installed." "Grillo $SHOWN è installato."
    if [ "$2" = 1 ]; then
        # Without the version: a voice can take the 0.2 of 0.2.19 for a date (grillo/versions.py)
        open_app || speak "Grillo is installed, but I could not open it. Open Grillo from the Applications folder." \
            "Grillo è installato, ma non sono riuscito ad aprirlo. Apri Grillo dalla cartella Applicazioni."
    elif [ "$APPS" = "$HOME/Applications" ]; then
        tell "Open Grillo from the Applications folder inside your home folder." \
            "Apri Grillo dalla cartella Applicazioni che sta nella tua cartella Inizio."
    else
        tell "Open Grillo from the Applications folder." "Apri Grillo dalla cartella Applicazioni."
    fi
    [ -n "$from" ] && return 0
    tell "The first time, open System Settings, Privacy and security, and turn on Grillo under Accessibility, Input monitoring and Screen recording." \
        "La prima volta apri Impostazioni di Sistema, Privacy e sicurezza, e attiva Grillo in Accessibilità, Monitoraggio input e Registrazione schermo."
    tell "Grillo asks for them one at a time and goes on by itself. It asks for the microphone when you first talk to the assistant." \
        "Grillo li chiede uno alla volta e prosegue da solo. Il microfono lo chiede la prima volta che parli con l'assistente."
}

# --- uninstall -------------------------------------------------------------------------------------------------------

uninstall() {  # $1: 1 for --purge
    local dir item left=0
    if [ -d "$ROOT" ]; then
        one_at_a_time
    fi
    stop_grillo
    settle closed
    if [ "$1" = 1 ]; then
        # Before the app goes: tccutil only knows an identifier macOS can still find.
        tccutil reset All "$IDENTIFIER" >/dev/null 2>&1 || tell \
            "I could not reset the permissions: remove Grillo from the lists in System Settings, Privacy and security." \
            "Non sono riuscito ad azzerare i permessi: togli Grillo dagli elenchi in Impostazioni di Sistema, Privacy e sicurezza."
    fi
    while IFS= read -r dir; do
        ours "$dir/Grillo.app" || continue
        if [ ! -w "$dir/Grillo.app" ]; then
            tell "A Grillo in the Applications folder belongs to another person of this Mac: I leave it there." \
                "Un Grillo nella cartella Applicazioni è di un'altra persona di questo Mac: lo lascio lì."
            continue
        fi
        rm -rf "${dir:?}/Grillo.app" 2>/dev/null || left=1
    done <<EOF
$(app_dirs)
EOF
    rm -f "$HOME/Library/LaunchAgents/$IDENTIFIER.login.plist" 2>/dev/null || left=1  # the start at login
    for item in $INSTALLED; do
        rm -rf "${ROOT:?}/$item" 2>/dev/null || left=1
    done
    rm -f "${ROOT:?}"/reader.heartbeat.* 2>/dev/null || left=1
    if [ "$1" = 1 ] && [ ! -L "$ROOT" ]; then
        rm -rf "${ROOT:?}" 2>/dev/null || left=1
    fi
    [ "$left" = 0 ] || fail 1 "Some files of Grillo could not be removed." "Non sono riuscito a togliere alcuni file di Grillo."
    if [ "$1" = 1 ] && [ -L "$ROOT" ]; then
        tell "Grillo has been removed. Its folder is a link to another place, so I did not delete the settings and data there." \
            "Ho tolto Grillo. La sua cartella è un collegamento a un altro posto, quindi non ho cancellato le impostazioni e i dati che stanno lì."
    elif [ "$1" = 1 ]; then
        tell "Grillo, its settings and its data have been deleted. Keys you saved stay in the keychain." \
            "Ho cancellato Grillo, le sue impostazioni e i suoi dati. Le chiavi salvate restano nel Portachiavi."
    else
        tell "Grillo has been removed." "Ho tolto Grillo."
        tell "Your settings stay in the folder Library, Application Support, Grillo. To delete them too, uninstall with --purge." \
            "Le tue impostazioni restano nella cartella Libreria, Application Support, Grillo. Per cancellarle, disinstalla con --purge."
    fi
}

# --- this Mac --------------------------------------------------------------------------------------------------------

check_mac() {  # sets ARCH
    local version
    version=$(sw_vers -productVersion 2>/dev/null)
    [ "${version%%.*}" -ge "$MINIMUM_MACOS" ] 2>/dev/null || fail 1 \
        "Grillo needs macOS $MINIMUM_MACOS or later. Nothing was installed." \
        "Grillo richiede macOS $MINIMUM_MACOS o successivo. Non ho installato niente."
    ARCH=$(uname -m)
    # A Terminal opened with Rosetta says x86_64 on an Apple chip
    [ "$(sysctl -n hw.optional.arm64 2>/dev/null)" = 1 ] && ARCH=arm64
    case $ARCH in
        arm64 | x86_64) ;;
        *) fail 1 "Grillo does not work on this processor. Nothing was installed." \
            "Grillo non funziona con questo processore. Non ho installato niente." ;;
    esac
}

main() {
    local from='' open=0 remove=0 purge=0
    PATH='/usr/bin:/bin:/usr/sbin:/sbin'
    export PATH
    unset CDPATH
    trap '' PIPE
    speaks_italian && ITALIAN=1
    [ "$GRILLO_CERT" = "$DEVELOPMENT_CERT" ] && tell \
        "This is a development copy of the install script, with a test key: it cannot install a released Grillo." \
        "Questa è una copia di sviluppo dello script, con una chiave di prova: non può installare un Grillo rilasciato."
    while [ $# -gt 0 ]; do
        case $1 in
            --open) open=1 OPEN=1 ;;
            --uninstall) remove=1 ;;
            --purge) purge=1 ;;
            --from)
                [ -n "${2:-}" ] && [ -d "$2" ] || fail 1 "The option --from needs a folder." \
                    "L'opzione --from vuole una cartella."
                from=$2
                shift
                ;;
            *) fail 1 "Unknown option. The options are --open, --uninstall, --purge and --from." \
                "Opzione sconosciuta. Le opzioni sono --open, --uninstall, --purge e --from." ;;
        esac
        shift
    done
    [ "$purge" = 1 ] && [ "$remove" = 0 ] && fail 1 "The option --purge goes with --uninstall." \
        "L'opzione --purge va insieme a --uninstall."
    [ "$(id -u)" != 0 ] || fail 1 "Run this command without sudo: Grillo is installed only for you." \
        "Esegui il comando senza sudo: Grillo si installa solo per te."
    [ -n "${HOME:-}" ] && [ -d "$HOME" ] || fail 1 "There is no home folder." "Non trovo la cartella Inizio."
    SUPPORT="$HOME/Library/Application Support"
    ROOT="$SUPPORT/Grillo"
    command -v lockf >/dev/null && command -v lsof >/dev/null || fail 1 \
        "This version of macOS lacks a command this script needs." \
        "A questa versione di macOS manca un comando che serve allo script."
    [ "$remove" = 1 ] || check_mac

    WORK=$(mktemp -d "${TMPDIR:-/tmp}/grillo-run.XXXXXX") || fail 1 "I cannot create a temporary folder." \
        "Non riesco a creare una cartella temporanea."
    trap cleanup EXIT
    trap 'exit 1' INT TERM HUP
    mkdir -p "$SUPPORT" 2>/dev/null
    if [ "$remove" = 1 ]; then
        uninstall "$purge"
    else
        install_grillo "$from" "$open"
    fi
}

{ main "$@" </dev/null; exit $?; }
