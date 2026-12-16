# Radio broadcast automation, playout and streaming software: screen reader accessibility for blind DJs and hosts (as of December 2026)

## 1. StationPlaylist (SPL) Studio, Creator and Track Tool with the NVDA add-on: what is announced, and when

### Takeaway
The NVDA StationPlaylist add-on is still actively developed in late 2026. The current line is 27.01, which requires NVDA 2026.3.2, with a 26.07.x LTS branch for older NVDA. Joseph Lee handed maintenance to Christopher Duffley, and the readme also credits Marco Steinebach. The add-on uses four mechanisms:
- **Automatic speech or beeps** for Studio status-bar toggles ("…On"/"…Off"), library scan progress, intro and outro alarms, the microphone alarm and "cart stopped".
- **Direct read commands** such as remaining time and elapsed time.
- **The "SPL Assistant" layer**: about 30 one-key status reads.
- **"SPL Controller"**: a global layer that drives Studio from any application.
Creator, Track Tool, Remote VT, SPL Recorder, Streamer and the SAM, SPL and AltaCast encoders are also supported.

### Cited Findings
**Versions, maintainers and requirements**
- The current readme lists Christopher Duffley and Marco Steinebach as authors, with Joseph Lee and Geoff Shang credited as earlier authors. It says the add-on "requires StationPlaylist suite 6.10 or later". — [GitHub readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); repo now at [ChrisDuffley/stationPlaylist](https://github.com/ChrisDuffley/stationPlaylist)
- Supported apps: Studio, Remote Studio, Creator, Track Tool, Recorder (SPL and VT), Streamer, and the SAM, SPL and AltaCast encoders. — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)
- Changelog timeline (versions follow year.month). The changelog itself gives no explicit dates. — [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
  - **25.11 / 25.06.9-LTS:** initial support for SPL 6.20 and Remote Studio.
  - **25.12:**
    - Adds a "cart stopped" announcement option.
    - SPL Controller can target local Studio, Remote Studio or both.
    - Elapsed and remaining time can be read for voice tracks and carts.
  - **26.01:** requires NVDA 2025.3.2.
  - **26.03.1:** track comments are stored as JSON.
  - **26.05:**
    - Requires NVDA 2025.3.3.
    - Adds a "command priority" setting for conflicts with Studio's own shortcuts.
    - Adds a crossfade command in SPL Controller.
  - **26.06:** removes the SPL touch mode commands.
  - **26.07 (LTS):**
    - Last series for 32-bit NVDA and Studio 6.0x.
    - Shows an "SPL Assistant" braille flash when the layer is entered.
  - **26.08:** requires 64-bit NVDA 2026.1 and removes the add-on's localizations.
  - **26.09:** restores track finder search history (20 entries).
  - **26.10:** adds a break note insertion dialog.
  - **26.11 / 26.11.2:**
    - Requires NVDA 2026.3.
    - Adds Studio 6.21 support, including the live assist elapsed timer and cart names in Remote Studio's Cart Explorer.
  - **26.12:**
    - Configuration moves to a "stationPlaylist" subfolder.
    - Adds VT Recorder announcement commands, labels for unlabeled controls, and braille time abbreviations.
  - **27.01:** requires NVDA 2026.3.2 and is a mandatory, non-downgradable migration.
- On 21 March 2026, Joseph Lee announced 26.04 and laid out the roadmap:
  - Drop Studio 6.0/6.01, and urge users to move to at least 6.11 (preferably 6.20).
  - "LTS26" is the last series for 32-bit NVDA and Windows 10. Its last release is expected no earlier than January 2027.
  - 26.04.2 hotfix: in Studio 6.10+, Control+Alt+End now runs Studio's own "play end of track" preview command instead of the add-on's "announce last column".

  — [nvda-users, 26.04 post](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/kbo9szJLJ5k)
- 26.07 was announced on 20 June 2026:
  - Last release planned for NVDA 2025.3.3.
  - The changelog was removed from the readme.
  - Users were told to upgrade to NVDA 2026.1.1 by 1 July 2026.

  — [nvda-users, 26.07 post](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/lRRqxn3XJRs)
- Conflicting signal: in April 2023, an NVDA contributor in nvaccess/nvda issue #14850 described the add-on as "no longer actively maintained". New maintainer Chris Duffley said there that he lacked time and expertise. The 2025–2026 changelog shows very active development since then. — [NVDA issue #14850](https://github.com/nvaccess/nvda/issues/14850); contradicted by [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)

**Automatic announcements (no key press)**
- **Status bar toggles (from the internals document):**
  - The add-on listens for name-change events on Studio's Delphi `TStatusBar`.
  - Status bar item 1 carries library scan progress or playback status.
  - Any other status-bar item whose text ends in "On" or "Off" is treated as a toggle. This covers automation, microphone, line in, cart edit/insert mode and record to file. It is spoken as words or played as a beep wave file, depending on the "status announcement" setting, and is always shown in braille.
  - Turning cart edit mode on, or the microphone on, triggers extra actions: the add-on announces that Cart Explorer is in use, or starts the microphone alarm.
  - Schedule announcements cache the last value so they are not repeated.

  — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Intro and outro alarms:**
  - Driven by Delphi `TStaticText` remaining-time events.
  - The outro tone is 440 Hz. The intro tone is about 512 Hz ("an octave above middle C").
  - Since add-on 6.0, a spoken warning can replace or add to the beep.
  - The outro (end-of-track) alarm can be set up to 59 seconds and the intro alarm up to 9 seconds.

  — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md). The readme describes the default as a beep "when about five seconds remain in the outro and/or intro". The output can be a beep, a message or both (Alt+NVDA+1 opens the alarm settings). — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)
- **Microphone alarm:** beeps or speaks when the microphone has been active for a while. Lee states the design goal that it must not fire if the microphone is switched off before the timeout, a bug he had observed in the JAWS scripts. — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Other automatic announcements:**
  - "cart stopped" when a cart finishes playing (optional, 25.12+).
  - A sound when listener requests arrive (Studio `TRequests` window).
  - Optional automatic announcement of artist and title. It relies on object navigation because Studio's own option for this is broken.

  — [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Library scan:**
  - Shift+NVDA+R in local Studio cycles the scan announcement settings (older docs give Alt+NVDA+R).
  - SPL Assistant Shift+R and SPL Controller Shift+R report scan progress.
  - Since 25.12, scan announcements are local-Studio-only. 26.01 made scan reporting less verbose.
  - Removed messages: "0 items in the library" and "monitoring library scan" were removed in specific cases (19.01.1, 21.03). "scan start" is no longer spoken in Remote Studio's insert tracks dialog (26.01).

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
- **Messages that were deliberately removed to cut noise:**
  - "blank" for empty columns (25.08).
  - "no track playing" when the next track title is shown (25.12).
  - "Not selected" for the playing track (5.6).

  — [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)

**On-demand direct commands (in Studio)**
- **Time:**
  - Remaining time of the current track, voice track or cart: Control+Alt+T. Elapsed time: Alt+Shift+T. Both use the Studio API. Studio 6.21 adds the live assist elapsed timer.
  - "Broadcaster time": NVDA+Shift+F12 gives the time to the top of the hour, with minutes and seconds when pressed twice. The internals document describes the opposite double-press behaviour.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Track Finder:**
  - Control+NVDA+F opens the dialog. It is case-sensitive and matches artist or title, and reports an error when nothing is found.
  - NVDA+F3 / NVDA+Shift+F3 find the next or previous match.
  - Variants: Column Search (search a specific column such as duration or file name) and Time Range Finder (tracks within a minimum and maximum duration).
  - Since 26.06, find terms are shared with Studio's own track finder.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
- **Columns explorer and column navigation:**
  - Control+NVDA+1…0 reads column slots 1–10. A double press shows the content in a browse-mode window.
  - Control+NVDA+- shows all columns in a browse-mode window.
  - Control+Alt+Left/Right move between columns. Control+Alt+Up/Down move between tracks and announce the current column.
  - Default slots: artist, title, duration, intro, outro, category, year, album, genre, mood. Slots are configurable separately for Studio, Creator, Track Tool and Remote VT.
  - NVDA+V switches between screen order and a custom column order (21.01+).
  - Studio 5.10+ playlist viewer has 18 columns.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Cart Explorer:** Alt+NVDA+3. One press announces which jingle is assigned to a cart key, and two presses play it. — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)
- **Track time analysis:** SPL Assistant F9 marks a start and F10 computes the result. It announces the number of selected tracks and their total duration (mm:ss). — [Lee blog 2015](https://joslee22590.blogspot.com/2015/08/stationplaylist-add-on-internals-all.html)
- **Settings and profiles:**
  - Alt+NVDA+0 opens settings. Alt+NVDA+P opens broadcast profiles (per-show settings).
  - Control+NVDA+C saves settings. Control+NVDA+R reloads them, and three presses reset them.
  - The readme recommends disabling NVDA audio ducking.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)

**SPL Assistant layer (enter the layer key in Studio, then one key; a beep confirms entry)**
- **A:** automation status
- **C:** current track title (JAWS layout: Shift+C)
- **D:** remaining playlist duration (JAWS layout: R)
- **Control+D:** control keys enabled
- **E:** metadata streaming status; Shift+1…4 and Shift+0 give the status of each metadata URL and of the DSP encoder
- **F:** find track
- **H:** music duration for the hour slot; Shift+H: remaining duration in the hour slot
- **I:** listener count
- **K / Control+K:** go to / set place marker
- **L:** line in
- **M:** microphone
- **N:** next scheduled track title
- **O:** playlist hour over/under by
- **P:** playing or stopped; Shift+P: pitch
- **R:** record to file
- **Shift+R:** library scan
- **S:** scheduled start of the track; Shift+S: time until the selected track plays
- **T:** cart edit/insert mode on or off
- **U:** Studio uptime
- **W:** weather and temperature
- **Y:** playlist modified
- **F8 / Shift+F8:** playlist snapshots / playlist transcripts
- **F9 / F10:** track time analysis
- **F12:** switch to a predefined profile
- **F1:** layer help

Many of these are unavailable in Remote Studio. — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [Lee blog 2015](https://joslee22590.blogspot.com/2015/08/stationplaylist-add-on-internals-all.html)

**SPL Controller (global layer, usable from any app)**
- **Playback:** P or Enter plays; Control+Down goes to the next track with crossfade; U pauses; S fades out; T stops instantly.
- **Microphone, automation, line in:** M / Shift+M / N (microphone on, off, on without fade); A / Shift+A (automation on/off); L / Shift+L (line in on/off).
- **Reads:** R remaining time; C / Shift+C current and next track with duration; Q Studio status.
- **Local only:** Shift+R scan progress; E encoders; I listeners.
- **Carts:** F1, Control+1 and so on trigger carts (not in Remote Studio).

— [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)

**Creator, Track Tool, encoders and Voice Track (VT) Recorder**
- **Creator and Remote VT playlist editor:**
  - Alt+NVDA+1 scheduled time, Alt+NVDA+2 total duration, Alt+NVDA+3 when the selected track plays, Alt+NVDA+4 rotation and category.
  - Column navigation works in Creator, Track Tool and Remote VT.
  - 26.04 fixed NVDA sluggishness in Creator's date and hour combo boxes.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md); [26.04 post](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/kbo9szJLJ5k)
- **Track Tool:** exposes the intro, outro and hook fields beside the track list, plus Columns Explorer. — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)
- **Encoders (SAM, SPL, AltaCast, Streamer):**
  - F9 / F10 connect / disconnect the selected encoder; Control+F9 / F10 do the same for all.
  - Control+NVDA+1–5 read position, label, format, settings and status.
  - Options: switch to Studio on connect, play the first track on connect, monitor in the background.

  — [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)
- **VT Recorder:** its app module needs Studio to be running. 26.12 added announcement commands for it. — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)

### Inferences
- The design pattern is: push critical timing information (alarms, status toggles) automatically as beep and/or speech, and keep everything else as a single-key "pull" through a layer. For a blind host, the Assistant layer replaces glancing at the screen.
- Speech output is deliberately terse. Several releases removed chatty messages, which shows that verbosity during live broadcasting is a real complaint.

### Gaps
- No documentation found that quotes exact spoken strings for the alarms (for example, the wording of the outro warning) or the status-bar toggles. These strings are Studio's own status bar texts, ending in "On"/"Off", but the exact texts were not retrieved.
- Microphone alarm default interval and the exact library scan announcement modes were not found in the retrieved text.

## 2. JAWS scripts for StationPlaylist (Hartgen Consultancy) and why SPL dominates among blind broadcasters

### Takeaway
Brian Hartgen sells actively maintained, commercial JAWS scripts for SPL (scripts 6.1 and 6.2; JAWS 2022–2026; £30 a year). Features include intro and track-end warnings that work even when SPL is not in focus, time remaining for all players, braille countdowns, and microphone status sounds. SPL is popular because its developer built it to work with screen readers out of the box. It is still a Delphi 7 app, though, and many controls are unlabeled for NVDA.

### Cited Findings
- **Hartgen scripts, versions and licensing:**
  - Scripts 6.2 (Build 9) and 6.1 (Build 12) installers.
  - Supports JAWS 2022–2026; English-only Windows and JAWS.
  - Annual subscription of £30 (about US$38), with an unlimited demo that shows periodic "demonstration mode" messages.
  - Covers Studio, Creator, Remote Voice Track and Streamer.

  — [Hartgen Consultancy, Studio page](https://hartgenconsultancy.com/studio)
- **Hartgen scripts, what is announced:**
  - Intro-ending warning and track-ending warning, each user-set in seconds. The track warning works "even when focus is outside StationPlaylist".
  - Time remaining for the main players, the voice track player and the cart player.
  - Braille countdowns for intro and track end, plus a count-up timer.
  - Sounds or messages for microphone status; notification when a jingle cart stops.
  - Check-box state and track-or-spot type of the focused item.
  - Quick keys to enable, disable and verify metadata streaming.
  - Track info (artist/title, length, file path) without opening properties, optionally in the JAWS Virtual Viewer.
  - Playlist column navigation and song search; bookmarks; quick notes (for example, song requests).
  - Breaknote tool, Track Tool support, SAM/SPL encoder support.

  — [Hartgen Consultancy](https://hartgenconsultancy.com/studio)
- "Broadcast It" (Brian Hartgen and Jonathan Mosen) is a 13-hour, 40-chapter audio tutorial on SPL with JAWS. It covers carts, the Track Tool, mixer setups, the SPL Encoder, Creator, voice tracking and the Hartgen scripts. Mosen founded ACB Radio in 1999 and was an early SPL adopter. — [mosen.org](https://mosen.org/broadcast-it-the-definitive-guide-to-stationplaylist-studio-and-jaws-for-windows/)
- The vendor's argument for SPL: "There's no more accessible a broadcast package than the StationPlaylist suite of products", which it describes as accessible out of the box. Scripts mean presenters don't need screen review to find remaining time. — [Hartgen Consultancy](https://hartgenconsultancy.com/studio)
- **Historical:** in 2015, three SPL screen reader solutions existed: JAWS (Hartgen), Window-Eyes (Jeff Bishop) and NVDA. Hartgen's scripts had a "cart learn mode". The Window-Eyes layout was later removed from the NVDA add-on, so Window-Eyes is abandoned. — [Lee blog 2015](https://joslee22590.blogspot.com/2015/08/stationplaylist-add-on-internals-magic.html); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
- **SPL developer Ross Levis's own account (April 2023):**
  - SPL is written in Delphi 7 and does not expose Windows accessibility interfaces.
  - Field labels are static text placed beside the fields, and "many blind users" on NVDA cannot read them. JAWS users have no such problem.
  - NVDA reads labels for standard TEdit controls but not for TntEdit (Unicode) controls.
  - Joseph Lee said NVDA uses screen review for some Studio Options controls, and that label detection is among the most requested fixes.
  - The issue was closed and turned into a discussion with no code change.

  — [NVDA issue #14850](https://github.com/nvaccess/nvda/issues/14850)
- The add-on works around unlabeled controls by calculating screen positions or parsing screen content. Add-on 25.12.2 added labels for track properties, the insert tracks search criteria and the Studio options dialog. — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md); [25.12.2 post (search result)](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/qvVODKxGADo)
- Studio is 32-bit while NVDA became 64-bit in late 2025. Studio API values had to be converted to signed 32-bit integers so that negative values, such as playlist overtime, are read correctly. — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md)

### Inferences
- JAWS gets SPL's static labels natively, while NVDA depends on the add-on. This partly explains why both ecosystems persist. NVDA users must keep the add-on in step with fast NVDA version requirements: four NVDA minimums in 2026 alone.

### Gaps
- The Hartgen keystroke summary and exact spoken phrasing were not retrieved; the page only says "concise messages".
- No firsthand groups.io (SPLScripts list, SPL user lists) threads were fetched. The [SPLScripts group](https://groups.io/g/SPLScripts/topics?page=4&after=1699859724854489019) exists as the subscriber list.

## 3. Other playout software: mAirList, RadioBOSS, RadioDJ, ZaraRadio, SAM, Jazler, PlayIt Live, SARA

### Takeaway
Only RadioBOSS ships an explicit screen reader mode, and it is partial. PlayIt Live is officially unsupported. For mAirList, RadioDJ, ZaraRadio, SAM Broadcaster and Jazler, no documented screen reader support was found. mAirList's REST API is a possible route to a third-party accessible front end. SARA is a new open-source playout built for NVDA, but still alpha-stage.

### Cited Findings
- **RadioBOSS (DJSoft):**
  - Accessibility since v5.4, tested with JAWS. Screen Reader Mode is enabled once with Ctrl+Shift+A or View > Accessibility.
  - Hotkeys: Ctrl+F9 reads the current track. Shift+F9 focuses the "Remaining time" text. F1–F4 open Explorer, Search, Scheduler and DSP. F6 focuses the playlist and F7 jumps between zones. Ctrl+E toggles broadcasting. Q adds a track to the queue.
  - Not accessible: the Segue Editor and the Advertisement Scheduler.
  - Known NVDA problems: playlists read cluttered after hiding columns; unlabeled icon buttons; the cartwall is reachable only via object navigation; slider names are not announced (2019).
  - The developer admits "RadioBOSS is not fully accessible yet" because its interface is graphic. The thread was last edited in October 2026.

  — [DJSoft forum](https://www.djsoft.net/community/threads/accessibility-radioboss-screen-reader-accessibility.4088/)
- **RadioBOSS 64-bit:** sliders are invisible to NVDA, and the developer advised using the 32-bit build. A 2024 NVDA-list review: parts are accessible, but scheduler fields lack labels; JAWS users find more labelled fields than NVDA users. — [DJSoft sliders thread](https://www.djsoft.net/community/threads/sliders-in-the-64-bit-version-of-radioboss.15604/); [nvda groups.io](https://nvda.groups.io/g/nvda/topic/thoughts_about_radio_boss_an/105342653) (from search snippets)
- **PlayIt Live:** the vendor says "PlayIt Software products do not support screen readers… The work required… is substantial", citing complex custom controls. An NVDA user could tab to buttons, but Enter did nothing. — [PlayIt feature request #133](https://www.playitsoftware.com/Support/FeatureRequests/133/Support-for-screen-readers--accessibility-); [PlayIt support forum](https://support.playitsoftware.com/support/discussions/topics/5000095449)
- **mAirList:**
  - Only accessibility data point: a November 2021 forum question saying a blind colleague found it "not compatible with braille", with no reply.
  - It has a REST remote API: HTTP GET/POST, default port 9300, basic auth, state reads and actions. This theoretically enables an accessible external client.

  — [mAirList forum](https://community.mairlist.com/t/question-from-a-blind-collegue/15251); [mAirList wiki REST](https://wiki.mairlist.com/config:remotecontrol:rest); [old wiki](https://www.mairlist.com/oldwiki/en/index.php/REST_Remote_Interface.html)
- **ZaraRadio:** described as "no longer actively maintained" with an outdated interface (abandoned). No screen reader documentation was found. — [FileHippo](https://filehippo.com/download_zararadio/)
- **SAM Broadcaster and RadioDJ:** no accessibility information found. The only SAM hit was an unanswered NVDA-list question. One disability site claimed SAM Vibe (Spacial's cloud app) is screen-reader compatible, but the page now returns 404, so the claim is unverified. — [disabled-world (404)](https://www.disabled-world.com/communication/broadcasts/accessible-broadcasting.php)
- **SARA (Simple Accessible Radio Automation, michaldziwisz):**
  - Technology and license: wxPython, BSD-3, Windows, WASAPI/ASIO output, BASS.
  - Features: multiple playlists, EBU R128 loudness, intro loops, news playlists with Markdown, and a local TCP control server on 127.0.0.1:51443.
  - Speech: uses the NVDA Controller to give "one concise announcement" when focus returns to the playing item. A helper add-on keeps Play Next silent.
  - Spoken intro countdown and remaining-time shortcut are only on the roadmap.
  - Status: "work in progress", release notes at v0.0.32.

  — [GitHub SARA](https://github.com/michaldziwisz/sara)
- On NVDA lists, users describe SPL as offering "an amazing experience for NVDA or JAWS users" but requiring the add-on. — [nvda groups.io broadcast software thread (snippet)](https://nvda.groups.io/g/nvda/topic/broadcast_software/96635396)

### Inferences
- In practice, the market for blind broadcasters is SPL (dominant) and RadioBOSS (secondary, partial), with newcomers like SARA built by blind developers on NVDA's controller API.

### Gaps
- No primary-source data for Jazler, RadioDJ or SAM Broadcaster Pro accessibility.
- No mAirList scripting examples aimed at speech output.
- The nvda.groups.io thread returned HTTP 402, so it was not read in full.

## 4. Streaming and mixing tools used by blind hosts: Mixxx, BUTT, AltaCast/Edcast, SPL Streamer, Voicemeeter, NVDA audio routing

### Takeaway
SPL's Streamer and the AltaCast and SAM encoders are covered by the NVDA SPL add-on, which offers connect/disconnect keys and status reads. Voicemeeter itself is inaccessible but has third-party accessible front ends. Mixxx remains poorly accessible: its skin widgets are not exposed to Qt Accessibility. NVDA's built-in Sound Split (2024.2+) is the standard way to keep speech out of the broadcast mix.

### Cited Findings
- **SPL Streamer and encoders (AltaCast, SAM, SPL):** F9/F10 connect and disconnect; Control+NVDA+1–5 read encoder position, label, format, settings and status; background monitoring option. — [SPL readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)
- **AltaCast:** a continuation of Oddcast/Edcast. AlternativeTo lists BUTT as the best free, open-source alternative. No screen reader documentation found for BUTT. — [AlternativeTo](https://alternativeto.net/software/altacast); [BUTT site](https://www.danielnoethen.de/butt)
- **Mixxx:**
  - The Qt Accessibility library is bundled but "not active for our skin widgets" (Launchpad, migrated to GitHub issue 7191).
  - Only preferences, menus and library are partially accessible.
  - Reported problems: controls missing from the tab order, on/off states (headphone cue) not announced, faders read as groups without values.
  - A user in 2015 reported "no screen reader reads it".

  — [Launchpad 1239812](https://bugs.launchpad.net/mixxx/+bug/1239812); [Launchpad 1981640](https://bugs.launchpad.net/bugs/1981640); [Launchpad 772025](https://bugs.launchpad.net/bugs/772025); [VirtualDJ forum](https://virtualdj.com/forums/200533/Old_versions/Blind_cousin_in_need_of_help.html)
- **Accessible DJ Software Google Group:** an active community where blind DJs share workflows. — [Google Groups](https://groups.google.com/g/accessibledjsoftware)
- **Voicemeeter:** a blind voice talent on the VB-Audio forum said Voicemeeter "has not accessibility features". "NVDA-Voicemeeter" (onyx-and-iris) is a standalone Python remote-control app, not an add-on:
  - Tabs for Settings, Physical Strip, Virtual Strip and Buses.
  - Control+M mute; Alt+number routes to A1–A5; Control+S solo; Control+O mono.
  - Slider modes for gain, gate, limit and EQ. Compressor and gate sliders are Potato-only.
  - Supports Basic, Banana and Potato.

  — [VB-Audio forum](https://forum.vb-audio.com/viewtopic.php?p=6843); [GitHub nvda-voicemeeter](https://github.com/onyx-and-iris/nvda-voicemeeter); [releases](https://github.com/onyx-and-iris/nvda-voicemeeter/releases)
- **VM Access:** a separate project that aims to make Voicemeeter Potato "fully accessible" with NVDA, JAWS and Narrator. — [GitHub VM-Access](https://github.com/mlapps88/VM-Access)
- **NVDA Sound Split** (core since 2024.2): sends NVDA speech to one channel and other apps to the other. NVDA+Alt+S cycles modes. It superseded the Sound Splitter add-on (Luke Davis / Joseph Lee). A March 2026 report says Sound Split settings reset after sleep or hibernate (NVDA 2025.3.3, Windows 11). — [NV Access In-Process](https://www.nvaccess.org/?p=30731); [soundSplitter](https://github.com/opensourcesys/soundSplitter); [nvda-users](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/eyrQXm0cXmo)
- **Volume Adjustment add-on (Oleksandr Gryshchenko):** can switch all NVDA output to the next audio device (NVDA+Windows+PageUp). Its predecessor is "Unmute". — [GitHub NVDA_Volume_Adjustment](https://github.com/grisov/NVDA_Volume_Adjustment/blob/main/README.md)

### Inferences
- A blind host's typical setup: route screen reader speech to a headphone-only device or channel (Sound Split or a separate device), run the playout and encoder via SPL plus the add-on, and handle mixing via Voicemeeter with an accessible front end or a hardware mixer.

### Gaps
- No search result covered BUTT's screen reader usability.
- No add-on named "Audio Manager" was found.
- Skype/Zoom remote co-hosting workflows were not researched in depth.
- No Hartgen Leasey or JAWS Picture Smart material was found in the searches (one search returned only irrelevant results).

## 5. Recurring problems reported by blind broadcasters

### Takeaway
The recurring pain points:
- Unlabeled controls in Delphi-based SPL dialogs, especially for NVDA.
- Breakage and churn from NVDA version requirements: 32-bit to 64-bit, mandatory configuration migrations.
- Conflicts between add-on shortcuts and Studio's own shortcuts.
- Verbosity during live shows.
- Graphic-only elements in competing products: cartwalls, sliders, colour-coded track types.

### Cited Findings
- **SPL labels:** unlabeled SPL fields for NVDA, called "one of the most requested fixes". — [NVDA issue #14850](https://github.com/nvaccess/nvda/issues/14850)
- **Shortcut conflicts:** Studio 6.10+ shortcuts conflict with add-on commands (Control+Alt+End). This led to the 26.05 "command priority" setting. — [26.04 post](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/kbo9szJLJ5k); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
- **Forced upgrades:**
  - Upgrade deadlines: NVDA 2025.3.3 by 30 April 2026, then NVDA 2026.1.1 by 1 July 2026.
  - 27.01 is a mandatory, non-downgradable configuration migration.
  - The 26.12 regression lost settings, encoder labels and track comments until 26.12.1.

  — [notice](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/r6oCz3DnZNY); [26.07 post](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/lRRqxn3XJRs); [changes.md](https://raw.githubusercontent.com/ChrisDuffley/stationPlaylist/master/changes.md)
- **RadioBOSS:**
  - Users asked for remaining-time counters to be placed in a status bar, as Foobar2000 does.
  - Track type is shown by colour only.
  - No documentation written for blind users.
  - Carts usable only with JAWS OCR on Windows 10 (one user).

  — [DJSoft forum](https://www.djsoft.net/community/threads/accessibility-radioboss-screen-reader-accessibility.4088/)
- **Remote Studio** lacks features available locally, such as metadata stream management, listener count and cart keys. — [addoninternals.md](https://github.com/ChrisDuffley/stationPlaylist/blob/main/addoninternals.md); [readme](https://raw.githubusercontent.com/josephsl/stationplaylist/master/readme.md)

### Inferences
- Timing information (remaining time, intro countdowns, top-of-hour) is the core need. Every mature solution (SPL add-on, Hartgen scripts) provides it both as automatic alerts and as an on-demand single key. Products that put it only on a visual counter (RadioBOSS early versions, PlayIt) draw complaints.

### Gaps
- The groups.io lists (SPLScripts, StationPlaylist users, the nvda list) and the AudioGames forum were not read directly: groups.io returned HTTP 402. Complaint frequency is therefore drawn from developer-side sources and vendor forums.
