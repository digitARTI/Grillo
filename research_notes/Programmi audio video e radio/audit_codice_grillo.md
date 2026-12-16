# Grillo code audit: readiness for audio/video editors and radio automation software

Repo state: branch `claude/ricerca-audio-video-c6a2f6`, HEAD `775de57` (Version 0.2.2). Read-only audit.
All paths relative to the repo root. "d" = the element dict built by `events.describe` (events.py:118-132),
with Italian keys (`nome`, `tipo`, `valore`, `intervallo`, `posizione`, `quanti`...).

Short version: Grillo is a **focus-driven, key-driven** reader. It reads well what has focus right after a key,
reads on demand (status bar, window, OCR, model), and has nothing that watches the screen, a value or a title
over time. For DAWs and playout software, the missing parts are: value changes that happen without a key,
non-focused meters and counters, list columns, region OCR/watch, and per-app scripts (keys and commands).

---

## 1. Events subscribed and what is said

### 1a. Classic WinEvents (out-of-context hook on all processes) — events.py:507-626
- Hooked ranges: `HOOKS` events.py:519-520 = EVENT_SYSTEM_FOREGROUND 0x0003; OBJECT_FOCUS 0x8005 ..
  SELECTIONREMOVE 0x8008 (focus, selection, selection add/remove); STATECHANGE 0x800A .. NAMECHANGE 0x800C
  (includes LOCATIONCHANGE 0x800B); VALUECHANGE 0x800E; TEXTSELECTIONCHANGED 0x8014; IA2 caret 0x11B; IA2 text
  selection 0x121.
- The callback only queues events (events.py:561-575; queue capped at 500 events, `_EVENT_QUEUE` events.py:524,
  any extra events are dropped with a warning). The second thread turns them into three generic signals
  (events.py:588-606):
  - `focus` (focus, foreground) ; `cursore` (caret/location of the caret object, text selection, IA2 caret) ;
  - `cambio` for `_CHANGES` = {0x8006,0x8007,0x8008,0x800A,0x800C,0x800E} (events.py:511): selection, state,
    **name, value**. The event carries **no payload**: hwnd/object/child are thrown away.
  - Classic menus / ComboLBox are read via MSAA right in the event (events.py:590-596, menu.py).
  - "Selection" events with a payload only within 0.5 s after a key and only for list item in a field / a tab
    (events.py:597-600, focus.py:99-112).
- Reader side (reader.py:474-485): `cambio` is **ignored unless it arrives within `AFTER_CHANGE` = 0.5 s after a
  key** (reader.py:93, 484). Then `_look` (reader.py:552-560, once per burst) → `_look_again`
  (reader.py:1151-1205) which re-reads **only the focused element** and says the *new* entries of `states(d)`
  that were not in the previous state (reader.py:1198-1203).

### 1b. UI Automation event handlers — events.py:629-749
- `AddAutomationEventHandler` on the root, TreeScope 7 (whole desktop) for (events.py:640, 717-718):
  LiveRegionChanged 20024, SystemAlert 20023, WindowOpened 20016 (only toast windows, events.py:676-679).
  Text = element name, or the names of up to 40 descendants, cap 600 chars (events.py:752-760).
- `AddNotificationEventHandler` (events.py:686-700, 720): raw text + activityId go to `_notification`
  (reader.py:585-594): first `module.notice()` (app module may keep it), else spoken as an announcement.
- `AddFocusChangedEventHandler` (events.py:702-713, 724): stores the event element (`mark_focus`) and triggers
  a look (`guarda`).
- Only the console module subscribes to TextChanged 20015, on one element (app_modules/console.py:268-289).
- **Not subscribed anywhere**: `AddPropertyChangedEventHandler` (Name, Value, RangeValue, ToggleState,
  ItemStatus, HelpText...), `AddStructureChangedEventHandler`, TextEditTextChanged, ActiveTextPositionChanged,
  SelectionItem/Invalidated events, Grid/Table events (grep: zero hits for PropertyChanged/StructureChanged).

### 1c. What is said for announcements (reader.py:562-583)
- From a pid that is **not the foreground process tree** (`front_processes` reader.py:312-330): dropped
  (reader.py:567-572; also for notifications reader.py:589-591). Windows toasts (pid 0) always count.
- Same text within `REPEATED` = 2 s: dropped (reader.py:94, 574-576); also dropped if just received via the
  NVDA/JAWS channels (577-578).
- Spoken `interrupt=False` (queued after the current speech) + braille message (reader.py:582-583).
- NVDA controller client / JAWS API messages (receivers.py; reader.py:609-630) count **even from background
  apps** and even repeated; split into chunks; backlog cap (`receivers.Backlog`, reader.py:623-626).

### 1d. Answers to the specific questions
- **Value change of the focused slider/trackbar**: yes, **only if a key was pressed in the last 0.5 s** (or
  0.12 s safety timer `AFTER_KEY` reader.py:92, 1127). Spoken = only the new number (the states delta), e.g.
  "42" (reader.py:1199-1203); braille updated only if the display isn't following a cursor (reader.py:1204-1205).
  Value changed by mouse drag, by playback, by MIDI controller, by automation: **silent**.
- **Non-focused controls**: never, except live regions/notifications/alerts from the foreground app.
- **Throttling**: the 0.5 s window after a key; one look per burst (reader.py:554-557); 500-event queue; 2 s
  dedup of announcements; foreground-only filter. There is no rate limiter for value changes, because value
  changes are not followed at all.

## 2. Sliders, ranges, progress bars, custom controls

- Roles spoken (reader.py:41-49): slider 50015 "slider", progress bar 50012, scroll bar 50014, spin box 50016.
- Value: `states()` reader.py:230-232 → if `ha_intervallo` (IsRangeValuePatternAvailable 30033) it says
  `RangeValue.Value` (30047) formatted `:g`, decimal comma in Italian. **No min/max, no percent, no unit, no
  SmallChange/LargeChange**; `Minimum/Maximum` (30049/30050) aren't even in `PROPERTIES` (events.py:51-62).
  Announcement = "Name, slider, 42" (parts/phrase reader.py:249-271).
- **The Value pattern string** (30045, e.g. "-6.0 dB", "00:01:23.456") is spoken **only for edit (50004) and combo
  (50003)** (reader.py:222-226), or LibreOffice cells (227-229). A slider/fader/knob/custom control that
  exposes only a ValuePattern string (common in JUCE, Qt, WPF custom controls) → **value not spoken**. When
  both are present the number from RangeValue wins over the string the app formatted.
- Progress bar: the same number, only when it has focus (rarely) or within 0.5 s of a key. No progress beeps.
- Custom control with no pattern (`tipo` 50025 custom, or pane 50033): role = LocalizedControlType or "element"
  (reader.py:255-259). A nameless pane/window is a "passing" element: said only if focus stays 0.25 s
  (focus.py:81-87, reader.py:1179-1189). If custom + no name + no value: the MSAA value (LegacyIAccessible.Value
  30093) is read and used **as the name**, flagged `paragrafo` (events.py:199-206, focus.py:61-64). Side
  effect: later changes of that same element are deliberately **not** re-read (reader.py:1170-1172, made for
  Writer paragraphs), so a custom-drawn control that exposes a changing MSAA value is read once.
- Learned labels (Grillo+E / Grillo+Shift+E with the model) can name an unnamed control, keyed on
  program+type+AutomationId or class+position (labels.py:1-11, 88; reader.py:1761-1808). They name things, but
  they don't add values or roles.

## 3. Lists, tables, grids, list views with columns (playlists)

- Focus on a list item (50007) / tree item (50024) / DataItem (50029): name + states (only "not selected" is
  said; reader.py:211-215) + "x of y" from PositionInSet/SizeOfSet 30152/30153 (reader.py:261-265; only when
  the provider or UIA supplies them). List item role isn't spoken (no 50007 entry in ROLES).
- SysListView32 in report view (most Win32 playout/DAW lists): the UIA name of the row is usually the first
  column only, so **the other columns aren't spoken**. No ItemStatus, no subitems, no headers by voice.
- Column header: only on **braille**, only for a focused element of type DataItem whose TableItemPattern gives
  headers, and only when the column changes (events.py:357-373; reader.py:930-940). Voice never says headers
  outside web pages.
- Grid/table navigation Ctrl+Alt+arrows with "column N"/"row N" and header: **only in web browse mode**
  (web.py:614-664; commands.py:347).
- Workaround that exists: object navigation (Grillo+Shift+Down = first child, Grillo+Shift+Right = next sibling;
  commands.py:88-92, reader.py:1683-1718, ControlViewWalker events.py:417-425) can walk into a row's
  sub-elements if the provider exposes them. It is slow and modal, and nothing reads "column 3 of current row"
  on demand.
- Classic combo lists / menus get "item, x of y" via MSAA (menu.py; docs/reader.md:185-190).
- LibreOffice Calc cells: "A1, 42", re-said when the value changes after a key (app_modules/libreoffice.py:82-95).

## 4. Status bar

- Command Grillo+End → `read_status_bar` (commands.py:82; reader.py:1645-1646) → `events.status_bar(hwnd)`
  (events.py:494-504): `FindFirst` of the first descendant with ControlType StatusBar 50017 in the foreground
  window, joins its children's names (deduplicated) or the bar's own name; otherwise "No status bar". Echoed to
  braille as a message (reader.py:948-968).
- **Not automatic** (no watch, no change event, no per-app choice of which bar or which field). It fails when the
  status area is custom-drawn or isn't typed as StatusBar (very common in DAWs: REAPER transport/time display,
  Audacity selection toolbar, playout countdowns).

## 5. When UIA gives nothing: fallbacks

| Fallback | Where | Trigger |
|---|---|---|
| MSAA via UIA proxy (implicit) | Windows itself | always |
| MSAA explicit: classic menus, ComboLBox | menu.py; events.py:590-596 | event |
| LegacyIAccessible.Value for nameless custom | events.py:199-206 | focus |
| IAccessible2 (LibreOffice only) | ia2.py; app_modules/libreoffice.py | focus/caret |
| Java Access Bridge | java.py; app_modules/java.py | SunAwt class |
| OCR whole window | Grillo+Shift+B reader.py:1439-1452 → understand.ocr_text understand.py:91-107 → ocr.read ocr.py:74-91 (Windows OCR or RapidOCR, `CONFIG.ocr_engine`) | on demand |
| Auto-OCR in "read window" | reader.py:1427-1437 if < `TOO_FEW`=3 named elements (understand.py:29) | Grillo+B |
| Screen review | Grillo+Shift+R reader.py:1830-1945; review.py (client area review.py:317-325, OCR + detect.py + roles.py rules; Enter = real mouse click review.py:300-314) | on demand, modal |
| Model description | Grillo+D (reader.py:1481-1485, understand.describe), Shift+D element crop (reader.py:1810-1826, understand.region_image 138), G question, R summary, Shift+E name | on demand, network/key |

- Pixel roles recognized by `roles.rules` (roles.py:23, 194-251): button, field, check box, option, drop-down, tab,
  item, text. **No slider, fader, knob, meter, waveform, timeline, clip, track.**
- **Region OCR**: no user command. The API exists (`ocr.read(rect)` ocr.py:74; `understand.region_image(rect)`
  understand.py:138) but only the window client area (review) or the focused element's rect (Shift+D, to the
  model) are used.
- **Watch a region / change detection**: none for the reader. The only pixel-change detector is
  `screen._observe_pixels` / `_signature` (screen.py:389-447), used by the *assistant* after its own clicks. The
  console module's polling thread is the only reader-side poller (console.py:190-218).

## 6. App modules

### Structure (app_modules/__init__.py)
- Base class `Module` (16-122). Class attributes for selection: `name`, `classes` (element UIA class prefixes),
  `window_classes` (foreground window class prefixes), `programs` (frozenset of exe names without ".exe",
  lowercase). Holds the reader as `self.l` (33-34).
- Hooks (all optional overrides):
  `applies_to(d)` 36-40 · `focus_now(d, window)` 44-47 (can **rewrite d**: name, value, flags — this is the de
  facto name/role/value override, e.g. libreoffice.py:82-95 sets `cella/valore`, `nome`) · `on_focus(d, window)`
  49-51 (return True to suppress the announcement) · `released()` 53-54 · `notice(text, activity, t)` 56-59
  (claim UIA notifications) · `key(vk, unit)` 61-64 (called for every passed-through key, **notification only**,
  in the reader thread just after the hook, cannot swallow or delay the key) · `menu_open(last)` 66-73 ·
  text: `text_at_cursor` 77, `line_and_position` 83, `line_with_selection` 89, `selection` 95 ·
  `follows_bar_cursor` 101, `can_write` 105, `reads_at_cursor` 109 · `rotor_context` 116, `read_from_here` 120.
- `Registry.for_device` (134-148): 1) first module whose `applies_to(d)` is true (element class), 2) foreground
  **window class**, 3) foreground **process name** via `programs.for_window` (programs.py:71-77 →
  `QueryFullProcessImageNameW`, lowercased, ".exe" stripped programs.py:25-52), else default. The list is
  hard-coded in `Registry.stock` (150-168): Java, Console, LibreOffice, Web. The module of the announced focus
  becomes `reader.module` (reader.py:1138-1145); `_focus_now` refines with the module (reader.py:1129-1136).
  Note: selection is by the **foreground window's** process; a plug-in window hosted by another process
  (bridged VST host) selects by that process's name.

### Examples
- **console.py**: the only module with its own thread (`_run`, 50 ms turns, console.py:190-218), a UIA TextChanged
  subscription on the focused element (268-289), a diff of visible lines (246-264), and it pushes a reader job
  `("output_console", ...)` into `self.l._q` (218), spoken by `reader._output_console` (reader.py:596-607). It
  claims Windows Terminal notifications via `notice` (316-324), uses `key` to drop pending output (347-350).
  **This is the template for a "watch something and speak" module.**
- **java.py** (module): replaces focus via the Java bridge; schedules a re-look by setting `self.l._verify`
  (app_modules/java.py:26-35).
- **libreoffice.py**: IA2 object from the last classic focus event; enriches d in `focus_now`; `on_focus` + `key` to
  read the line instead of the whole paragraph (97-122).
- **web.py**: delegates to `reader.web` (browse mode, quick keys via `keys.quick_ones`, keys.py:255-261).

### Hooks that do NOT exist (needed by an audio/radio module)
- No **per-module commands/scripts**: `COMMANDS` is global (commands.py:65-118); `_command` dispatches
  `getattr(reader, method)` (reader.py:1393-1398); `keys.json` accepts only existing method names
  (commands.py:300-302). A module can't add "Grillo+Shift+P = read playback position".
- No **key interception** for modules: only the reader's global capture (keys.py:229-234), Esc (251-254) and web
  quick keys (255-261) can swallow keys. A module can't bind a plain key (e.g. Space, J/K/L, F-keys) and announce
  the result **after the app has handled it**; `Module.key` fires at press time, with no "after N ms / after the
  next value/name change" callback (it can only set `self.l._verify`, which re-reads the focus).
- No **property/value-change hook** (`on_value_change(element, prop, old, new)`), no structure-change hook, no
  name-change hook for the window title.
- No **timer/poll API**: a module must spawn its own thread like console.py. It can only reach the reader by
  putting jobs in `self.l._q`, and **the job must already exist in `_JOBS`** (reader.py:111-148; checked by
  tests/test_reader_jobs.py). There's no generic `("say", text, interrupt)` job: `annuncio` is the nearest
  (foreground filter + 2 s dedup).
- No helper to **read a specific child by AutomationId / name / path** (only `events.find` by substring of name,
  events.py:463-478, and `descendants`, 481-491). `id_auto` (AutomationId) is read (events.py:61) but used only
  for labels.
- No **per-app settings** (the only per-program setting is braille presentation `app` in braille.json,
  braille_presentation.py:12-31). No per-app echo, verbosity or announcement policy.
- No **external IPC** (OSC, MIDI, HTTP, named pipe, REAPER/ReaScript bridge, StationPlaylist/RadioDJ APIs). The
  only inbound channels are the NVDA controller client and the JAWS API emulation (receivers.py), plus Grillo's
  internal channel.py.
- No way for a module to declare **regions** (OCR/pixel) or override the status bar lookup.
- Registry is hard-coded (no plugin discovery / user modules folder).

## 7. Keyboard

- Low-level hook (keys.py:166-167, 187-263). Grillo key (Ins / Caps Lock / Apps / Scroll Lock, keys.py:84-92)
  is a modifier: Grillo+key goes to `on_command` and is swallowed (235-250). **All other keys pass through** to
  the app and `on_key` is queued (262) → `reader._key` (reader.py:1074-1127) → `module.key` (1085), then a focus
  re-check 0.12 s later (1127) and acceptance of `cambio` signals for 0.5 s. That's the only "post-key" mechanism:
  it re-reads the **focused** element's states. If the key changes something non-focused (transport position,
  record arm on a track, the "on air" item), nothing is said.
- Every key **silences speech** (reader.py:498-503); Ctrl alone too.
- Echo: character echo / word echo (settings keyboard.echo_characters / echo_words, settings.py:332-335) speak
  **every printable key in any app, not only in edit fields** (reader.py:1090-1102: the echo isn't gated by
  `writes`). In a DAW where single letters/Space are shortcuts, the user hears "space", "r", "m". There's no
  "command key echo" (announcing the name of the shortcut or action).
- Layers/prefix keys: none in the NVDA/JAWS "layered keystroke" sense. The modal modes are search, label, question
  (keys.capture), screen review (reader.py:1903-1945), assistant confirmation, the rotor (Grillo+Alt+arrows, modes
  web/text/settings only, rotor.py:38-46) and touchpad mode.
- The assistant has a `press_keys` tool (tools.py:415-419), but it's not usable as a scripting layer for the reader.
- Elevated apps: not readable (docs/reader.md:306). Some playout systems run elevated.

## 8. Speech during audio playback

- The speech stream: `sounddevice.OutputStream`, `latency="low"`, WASAPI shared with auto-convert, 48 kHz
  (speech.py:602-636). **A separate output device can be chosen**: settings `audio.speech_output` /
  `audio.speech_output_api` (settings.py:464-477) resolved by `audio_devices.resolve` (audio_devices.py:91-127).
  This is the key feature for broadcast (speech on headphones/cue, program on the main output).
- Mono duplicated to all channels (speech.py:692): no left/right panning (e.g. "speech only in the left ear").
- No ducking, no attenuation of other apps, no awareness of playback (grep "duck": none). Exclusive-mode/ASIO
  DAWs on the same device will block or mute speech; a separate device is the only remedy.
- Earcons: `_SOUNDS` (speech.py:721-728) = listening, thinking, error, done, rotor. They're used only for the
  assistant (core.py:58) and the rotor (reader.py:1343). `error_signal` = winsound beeps (speech.py:75-83). No
  progress beeps, no value-to-pitch, no audio cues for meters/clipping.
- "Pause voice" in the Grillo menu (ui/__init__.py:43); Grillo+S toggles speech (commands.py:106).

## 9. Braille

- Element → `parts()` (name, role, state, position) → `braille_presentation.Presentation.text`, user rules in
  braille.json incl. per-role and **per-app** (`app` key) (braille_presentation.py:1-31, 288; reader.py:930-946).
  Slider abbreviations "crs"/"sld" (braille_presentation.py:109, 119). The value is the "state" part.
- Value changes after a key → the element is re-sent (reader.py:1204-1205) unless a text cursor is shown.
- Announcements/notifications → `braille.message` with a timeout (reader.py:583; docs/reader.md:530).
- Commands (status bar, title, OCR...) → message or scrollable reading via `_with_echo` (reader.py:948-968).
- Column header only on braille (reader.py:934-938). The window title is appended as "context" on a window change
  (reader.py:941-942, 1040-1046).
- No persistent status line / split display region (e.g. a fixed cell area showing time remaining).

## 10. Window title changes

- The title is spoken (prefixed) **only when the foreground hwnd changes** (reader.py:1040-1046; `_title`
  reader.py:301-306). Grillo+T reads it on demand (reader.py:1405-1406); Grillo+Del = title + focus (1408-1411).
- NAMECHANGE 0x800C of the top-level window only becomes a generic `cambio` within 0.5 s of a key, and
  `_look_again` checks the focused element only, so **title changes are never announced** (REAPER project
  name/dirty flag, playout "now playing" in the title, media players' track title).

## Docs, reports, known limitations

- `reports/` is empty. `docs/` contains no audio/video/radio material; the only audio-adjacent mention is VLC's
  Qt5 menus (docs/reader.md:200). No app module or test covers ranges, status bars or title changes
  (tests grep: no hits for `intervallo`/`status_bar`, except a language alias test).
- Known limits documented: no elevated apps / lock screen (docs/reader.md:306); Java limits (224-225); LibreOffice
  (307-310); touchpad untested on hardware (383-401); NVDA/JAWS receivers limits: 5000-char cap, queue loss,
  background apps allowed, "be quiet" requests ignored (453-467).
- Relevant external fact to verify: REAPER+OSARA and several playout tools (StationPlaylist, some JAWS/NVDA
  scripted tools) speak via UIA notifications or the NVDA controller client. Grillo would read those today:
  notifications only while the app is in the foreground, NVDA/JAWS channel always.

---

## Gaps for audio/video/radio apps

1. **No value tracking without a key**: VALUECHANGE/NAMECHANGE are discarded outside the 0.5 s window after a key
   (reader.py:484); no UIA PropertyChanged handlers. Faders moved by mouse/control surface, a playhead, timers,
   countdowns and meters are silent.
2. **No watching of non-focused controls** (a transport time, "on air" item, remaining time, record indicator,
   peak/clip LED) and no "speak when X changes" rule.
3. **Slider/fader reading is poor**: RangeValue number only, no min/max/percent/unit; the ValuePattern string
   ("-6.0 dB", "L30") is ignored for sliders/custom controls (reader.py:222-232).
4. **List views with columns**: only the row name is spoken; no column headers by voice, no subitems, no "read
   column N" command, no column navigation outside web pages; no table summary ("row 12 of 240, 8 columns").
5. **Status bar**: on demand only, first UIA StatusBar only, no auto-announce on change, no per-app field
   selection, nothing for custom-drawn status areas.
6. **Title changes not announced**; no on-demand "title diff" or a per-app regex to extract position or project.
7. **No region OCR / region watch**: no command to OCR a defined rectangle, no saved regions per app, no
   pixel-change watcher, no OCR of a timecode display on a timer.
8. **Pixel review has no audio vocabulary**: no slider/knob/meter/timeline/waveform/clip roles (roles.py:23).
9. **App-module API is too narrow**: no scripts/commands per app, no key bindings or interception, no post-key
   "announce after the app reacts" hook, no property/structure/name-change hooks, no timer API, no
   generic say job, no find-by-AutomationId helper, no per-app settings, hard-coded registry
   (app_modules/__init__.py:150-168).
10. **Key echo is not app-aware**: character echo fires on single-letter shortcuts in non-edit contexts
    (reader.py:1090-1102); no "action echo" for transport keys.
11. **No external integration**: no OSC/MIDI/HTTP/named pipe/ReaScript/playout API clients.
12. **Speech/audio**: no ducking, no panning or ear selection, no earcons for progress/levels/beats, no
    countdown beeps; only a device selector.
13. **Background apps**: UIA notifications/live regions from a non-foreground playout app are dropped
    (reader.py:567-572, 589-591), which is a problem for "alert me when the next item starts" while working
    elsewhere.
14. **Elevated apps** unreadable (no uiAccess).
15. **Braille**: no persistent status/region cells; values only as transient element refreshes.

## Extension points (where new code would plug in)

- **New app modules**: a file in `grillo/app_modules/` subclassing `Module` with `programs = frozenset({"reaper",
  "audacity", "splstudio", "mairlist", "radiodj", "resolve", "protools", "forge..."})`, plus one line in
  `Registry.stock` (app_modules/__init__.py:162-168). Override `focus_now` to enrich d (value string, column
  texts, header), `on_focus` to customize/suppress, `notice` to claim app notifications, `key` to arm post-key
  checks.
- **Background watcher**: copy the console.py pattern (own thread + UIA event subscription on a chosen element +
  push a job to `self.l._q`, console.py:190-218, 268-289). Needs a new job name in `_JOBS` (reader.py:111-148)
  and a reader method, e.g. `("watch_change", text, interrupt, t)`.
- **Value change pipeline**: (a) widen `_on_signal` (reader.py:474-485) to keep `cambio` for the focused hwnd
  outside the key window, with a throttle; or better (b) add `AddPropertyChangedEventHandler` for
  RangeValue.Value 30047, Value 30045, Name 30005, ToggleState 30086 on the focused element (in
  `events.Announcements._run`, events.py:658-732, re-registered on focus change) and route to a new
  `Module.on_property(d, prop, value)` hook with a default "say new value of focused slider" (throttled).
- **Slider phrasing**: `states()` reader.py:230-232 (add min/max/percent, prefer ValuePattern string for 50015/
  50012/50025 when present); add 30049/30050 (Min/Max) and 30051/30052 to `PROPERTIES` (events.py:51-62).
- **Columns**: a helper in events.py next to `column_header` (events.py:357-373) that reads the focused row's
  children/GridItem cells + headers; new commands (Grillo+Ctrl+1..9 "read column N") in `commands._commands`
  (commands.py:65-118) + reader methods; reuse web.py:616-664 logic for desktop grids.
- **Status bar**: generalize `events.status_bar` (events.py:494-504) with a per-module override (e.g.
  `Module.status_text(window)`) and an optional watcher that announces changes.
- **Title**: handle EVENT_OBJECT_NAMECHANGE with OBJID_WINDOW on the foreground hwnd in `Signals._one`
  (events.py:588-606) → new job → `Module.on_title(old, new)` (default: silent; audio modules extract
  position/state with a regex).
- **Region OCR/watch**: build on `ocr.read(rect)` (ocr.py:74) and `screen._signature` (screen.py:389-397) for
  cheap change detection; per-app regions stored like labels.json (labels.py) next to the settings.
- **Per-module commands and key interception**: extend `Keys` (keys.py:255-261 shows the `quick_ones` pattern
  already used by web) to a per-module key table that can swallow or pass through and schedule a post-key
  announcement; extend `reader._command` (reader.py:1393-1398) to look up `self.module.commands` first.
- **Echo policy**: gate character echo with `self.module.can_write(...)` or a module flag (reader.py:1090-1102).
- **Speech/earcons**: `Speaker.sound` (speech.py:226-234) + `_SOUNDS` (speech.py:721-728) for progress/countdown
  tones; panning in `_play` (speech.py:692) where mono is copied to all channels; device choice already in
  settings.py:464-477.
- **External IPC**: a new receiver-like component (receivers.py pattern: thread → `Intake` → reader queue) for
  OSC/HTTP/pipe, feeding `detto_da_app` (`_spoken_from_app`, reader.py:609-630), which already accepts
  background speech.
- **Braille**: `braille_presentation` per-app rules exist; a status region would need braille.py changes.
