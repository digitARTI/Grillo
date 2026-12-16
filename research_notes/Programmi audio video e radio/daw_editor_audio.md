# DAWs and audio editors for blind users: screen reader access on Windows and macOS (late 2026)

Research date: 2026-12-10. About 17 tool calls. Some vendor pages only partly fetched (noted inline). Anything not backed by a fetched source is in Gaps or marked as unverified.

## 1. REAPER + OSARA: how it is built and what it announces

### Takeaway
OSARA is still the most detailed "consequence announcement" design in any audio program. It is a native REAPER extension, not a screen reader add-on, so it works the same with NVDA, JAWS and VoiceOver. It speaks the result of every navigation or editing action, and it has a large set of on-demand report hotkeys and a configuration dialog for verbosity. It is actively developed: the latest snapshot, 2026.11.15.2381, is dated 15 Nov 2026.

### Cited Findings
- **What it is.** OSARA is a REAPER extension that makes REAPER accessible to screen reader users. It runs on Windows and Mac and builds on the concepts of the abandoned ReaAccess extension. — [OSARA site](https://osara.reaperaccessibility.com/)
- **Status.** Latest development snapshot 2026.11.15.2381 (commit 276ec1c8), dated Sun 15 Nov 2026. Installers come from the snapshots page, and the About action (Ctrl+F1) shows the snapshot date. — [OSARA snapshots](https://osara.reaperaccessibility.com/snapshots/)
- **Requirements.** OSARA needs REAPER 6.44 or later, and the latest stable SWS/S&M extension is recommended. Alternative keymap layers need REAPER 7.0 or later. — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Screen reader bridge.** On Windows OSARA talks to screen readers through MSAA and UIA. The readme says it was tested with NVDA and VoiceOver. — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Automatic announcements (consequence reporting):**
  - Reports track information when you move to a track.
  - Reports changes to track mute, solo, arm, input monitor, phase and volume.
  - Reports item information when you move to an item.
  - Reports the edit cursor position after moving by measure, beat, pixel, grid unit, note, or to project start or end.
  - Reports track and take envelope selection, and reports markers as you move to them.
  - Reports "automated" after the value of an automated FX parameter.
  - Shortcut help (F12) speaks the action a key would run, without running it.
  - When a track is armed, it reports incoming MIDI notes.

  — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Speech examples.** Moving the edit cursor by beat speaks the full position, "bar 1 beat 2 0%". With "report full time" off, only the part that changed is spoken: "beat 2". In the MIDI editor, moving to a chord speaks the number of notes, then the cursor position. — [OSARA site](https://osara.reaperaccessibility.com/); [readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **On-demand report hotkeys (default OSARA keymap):**
  - Ctrl+Shift+J: edit/play cursor position, transport state, and the nearest markers and regions. Press once for measures.beats; press twice for minutes:seconds, when the ruler allows.
  - Ctrl+Shift+Space: track, item, time or MIDI selection. Press twice for a dialog listing all selections.
  - Ctrl+Shift+R: regions, last marker, and items at the cursor.
  - Ctrl+Win+J: project length.
  - Ctrl+Shift+P: ripple editing mode.
  - Ctrl+Shift+L: global or track automation mode.
  - O: tempo and time signature at the play cursor. Press twice to add or edit a tempo marker.
  - Alt+Shift+F5, F6, F7 and F9, and Ctrl+Shift+F8: lists of muted, soloed, armed, phase-inverted and monitored tracks. Press twice for a dialog.
  - Ctrl+Shift+U: peak and loudness statistics for the selected tracks or items.
  - Some reports have no default key, for example frozen tracks, track groups, and last-touched item length or take count.

  — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Meters and Peak Watcher:**
  - J and K speak the peak dB of channels 1 and 2 of the current track, or the input level if the track is armed. Shift+J and Shift+K do the same for the master track.
  - Peak Watcher speaks a notification when a level passes a threshold. The reading can be held until reset, held for N milliseconds, or not held.
  - Metric types: peak dB, several LUFS variants, loudness range, RMS variants, true peak, and gain reduction.
  - Keys: Alt+F11/F12 report watcher 1 (channels 1 and 2), Alt+Shift+F11/F12 report watcher 2, Alt+F10 and Alt+Shift+F10 reset, Ctrl+Alt+F10 pauses.

  — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Verbosity: configuration dialog (Ctrl+F12).** Each option is a toggle, and many also have bindable toggle actions:
  - Report position when scrubbing
  - Report time movement during playback/recording
  - Report full time for time movement commands
  - Move relative to the play cursor during playback
  - Report markers and regions during playback
  - Report time selection start and end while playing
  - Report transport play/pause/stop, and recording state separately
  - Report track numbers
  - Report FX when moving to tracks or takes
  - Report position when navigating chords in the MIDI editor
  - Report MIDI notes in the MIDI editor
  - Report changes made via control surfaces
  - Move cursor relative to adjusting item and time selection edges

  — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Context menus.**
  - Track input: Applications key or Shift+F10 (Ctrl+1 on Mac)
  - Track area: Ctrl+Applications (Ctrl+2 on Mac)
  - Routing: Alt+Applications (Ctrl+3 on Mac)

  — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Keymap.** The OSARA keymap is copied into REAPER's KeyMaps folder. The action "OSARA: Merge OSARA key map" merges it with the user's own map, and Help > Key bindings lists it. — [OSARA readme](https://github.com/jcsteh/osara/blob/master/readme.md)
- **Community.** Support is through the Reapers Without Peepers (RWP) group on groups.io. — [OSARA site](https://osara.reaperaccessibility.com/)
- **JAWS alternative.** AppleVis users recommend Snowman's JAWS scripts for REAPER for JAWS users, alongside OSARA. — [AppleVis comment](https://applevis.com/comment/198427)

### Inferences
- OSARA's design has three layers:
  1. Every cursor move or state toggle speaks its result.
  2. Hotkeys speak full status on demand, with a double press giving more detail or a dialog.
  3. A verbosity dialog controls speech during playback.
- This is the reference model for consequence announcements. It is possible because OSARA runs inside REAPER, with access to REAPER's internal state through the extension API and action hooks, rather than reading pixels or UI text.
- The "only the changed part is spoken" rule ("beat 2" instead of "bar 1 beat 2 0%") is a notable terseness technique.

### Gaps
- The fetched readme summary did not give exact phrasings for mute, arm, pan and volume changes (for example "muted" / "unmuted", or how volume dB and pan percent are worded). Unverified recollection, not confirmed in this session: OSARA speaks volume as "-6.00 dB" and pan as "20% left".
- The internal hooking mechanism (REAPER extension API, `hookcommand` / `hookpostcommand`, the control surface interface `IReaperControlSurface`) is not described on the fetched pages. A reader would need to check the source files in [github.com/jcsteh/osara](https://github.com/jcsteh/osara).
- No changelog entries for the 2026 snapshots were retrieved.
- ReaPack accessibility script repositories and RWP tutorials were not fetched.

## 2. Audacity: built-in accessibility, JAWS scripts, Audacity 4

### Takeaway
Audacity 3.x on Windows works well with JAWS, NVDA and Narrator through its own accessibility support, with some known inaccessible areas. Mac/VoiceOver support is limited. Audacity 4, on a new UI framework, is described in an August 2026 statement as only partly screen-reader accessible and not yet assessed against EN 301 549.

### Cited Findings
- "On Windows Audacity is known to work well with these screen readers: Jaws, NVDA, and on Windows 10, Narrator." — [Audacity manual: Accessibility](https://manual.audacityteam.org/man/accessibility.html)
- Not accessible to screen reader users on Windows: the amplitude envelope in audio tracks, Time Tracks, and Smart clips. On the Tools toolbar, only the Selection Tool can be used from the keyboard. — [Audacity manual](https://manual.audacityteam.org/man/accessibility.html)
- Mac: "The accessibility and usability of this version of Audacity is limited." Linux is even more limited. — [Audacity manual](https://manual.audacityteam.org/man/accessibility.html)
- The manual links a JAWS user guide (vip.chowo.co.uk) for Audacity 3.5.1. Support is through the audacity4blind mailing list. — [Audacity manual](https://manual.audacityteam.org/man/accessibility.html)
- The Selection Toolbar lets the user set exact ranges in time, samples or frames. With only a cursor and no selection, the "Length" field shows zero. — [Audacity manual: Selecting Audio](https://manual.audacityteam.org/man/audacity_selection.html)
- **Audacity 4 accessibility statement (revised 27 Aug 2026):**
  - Audacity 4 rebuilds the app on a new interface framework.
  - It is only partly accessible to screen readers and does not expose all UI information to OS accessibility APIs.
  - It has not yet been assessed against EN 301 549.
  - The only formal evaluation found covers 3.7.3 on Windows with JAWS, NVDA and Narrator.

  — [Audacity Accessibility Statement](https://www.audacityteam.org/legal/accessibility/); [Audacity VPAT](https://www.audacityteam.org/vpat/)
- On audacity4blind, users question the manual's earlier claim that toolbars are inaccessible. Keyboard selection depends on the Selection Toolbar. — [audacity4blind thread](https://ipv6.freelists.org/post/audacity4blind/Audacity-v-GoldWave)

### Inferences
- Audacity's model is mostly native focus announcements: the screen reader reads the focused track or toolbar field. It is not a separate consequence layer like OSARA.
- The move to Audacity 4 is a regression risk for screen reader users in 2026. Many blind users probably stay on 3.x.

### Gaps
- The exact track panel announcement could not be confirmed from fetched sources (unverified memory: track name, "Select On", "Mute On" and so on).
- Not confirmed: the speech produced by Audacity 3.x hotkeys such as Shift+J and Shift+K (cursor to track start/end) or the selection-boundary keys.
- No current status found for Gary Campbell's JAWS scripts for Audacity, and no NVDA add-on for Audacity was confirmed.
- Whether Audacity 4 uses Qt/QML was not confirmed from an Audacity source. Search returned only general Qt/MuseScore accessibility threads.

## 3. GoldWave and Sound Forge (Windows audio editors)

### Takeaway
GoldWave has maintained JAWS scripts: revision 80, July 2025, tested with GoldWave 7.2. NVDA users report an NVDA add-on and good keyboard use. For Sound Forge no current script set was found. MAGIX's own VPAT says accessibility work is still in progress.

### Cited Findings
- **JAWS scripts for GoldWave (Doug Lee, dlee.org):**
  - Revision 80, 1 Jul 2025, tested with GoldWave 7.2. Supports GoldWave 5.67 and later and JAWS 2019 and later.
  - Credits: Jim Grimsby (concept, 2004); Gary Campbell, Jim Grimsby, Jitendra and d.Ram Kumar (design, 2008–2013).

  — [JAWS Scripts for GoldWave](https://dlee.org/goldwave/)
- **GoldWave script hotkeys:**
  - Alt+Shift+E: elapsed time (speaks 0 when stopped)
  - Alt+Shift+A: last action
  - Alt+Shift+I: file format
  - Alt+Shift+P: progress of a running process
  - Insert+Q: configuration name and script revision
  - Insert+H: usage summary

  — [dlee.org GoldWave](https://dlee.org/goldwave/)
- **GoldWave automatic speech:**
  - Progress is spoken every 2 seconds or at each advance of 5% or more, when progress speaking is on.
  - Volume, balance and speed sliders in the device control window speak on focus and on change with arrows or PgUp/PgDn.

  — [dlee.org GoldWave](https://dlee.org/goldwave/)
- GoldWave is "a popular choice amongst NVDA users on Windows", and NVDA has an add-on for it (AppleVis user comment, Oct 2025). — [AppleVis](https://applevis.com/comment/198427)
- Users discuss JAWS scripts for GoldWave in the goldwave4theblind Google Group. — [goldwave4theblind](https://groups.google.com/g/goldwave4theblind)
- **Sound Forge Pro.** The MAGIX VPAT says the Sound Forge Pro team "is working on solutions that will enhance accessibility". No current JAWS or NVDA scripts were found. — [MAGIX VPAT Sound Forge Pro](https://www.magix.com/ca/support/technical-support/voluntary-product-accessibility-templates/sound-forge-pro/)

### Inferences
- The GoldWave scripts speak status on demand (elapsed time, last action) rather than reporting each edit. This is a lighter model than OSARA's.

### Gaps
- No source found for Jim Snowbarger's (Snowman) Sound Forge JAWS scripts or their status. Treat them as possibly abandoned or unverifiable.
- The name and store page of the NVDA GoldWave add-on were not confirmed.
- How the GoldWave scripts report selection start/end and meters was not found on the scripts page.

## 4. Adobe Audition

### Takeaway
Audition is effectively not screen-reader accessible. Adobe's own conformance report for 2025 marks Name/Role/Value and Keyboard as "Does Not Support".

### Cited Findings
- **Adobe Audition 25.2 for Windows, Accessibility Conformance Report** (dated 8 Aug 2025, evaluated July 2025):
  - 4.1.2 Name, Role, Value: Does Not Support. "Most controls" lack a programmatic name, role, state or value.
  - 2.1.1 Keyboard: Does Not Support. Most functions cannot be operated by keyboard alone.
  - 1.1.1 Non-text Content and 1.3.1 Info and Relationships: Partially Supports.

  — [Adobe Audition 2025 ACR (Windows)](https://www.adobe.com/accessibility/compliance/adobe-audition-2025-acr-windows-acr.html)
- There is a parallel macOS ACR. — [Adobe Audition 2025 ACR (macOS)](https://www.adobe.com/accessibility/compliance/adobe-audition-2025-acr-macos-acr.html)

### Gaps
- No third-party scripts for Audition were found.

## 5. Pro Tools (Flo Tools, VoiceOver, PTAccess) and Logic Pro (VoiceOver)

### Takeaway
On Mac, Pro Tools is used with VoiceOver. Avid has improved native support with help from Slau Halatyn. Flo Tools is a free set of Keyboard Maestro macros that adds on-demand state reports. Its latest version is 2026.8.2 (Sept 2026), and it is in maintenance mode. Logic Pro relies entirely on Apple's native VoiceOver support and is widely called the most accessible DAW.

### Cited Findings
- **What Flo Tools is.** Free, open-source macros that run in Keyboard Maestro alongside VoiceOver. Contributors are Chi Kim, Rocco Fiorentino and Slau Halatyn. Keyboard Maestro needs a paid licence. — [Production Expert, Oct 2026](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on); [GitHub flotools](https://github.com/flotools/flotools)
- **Platform correction.** Sources call Flo Tools Keyboard Maestro-based, not Hammerspoon-based. The GitHub page lists macOS 10.12 or later and Pro Tools 12.3 or later. — [Production Expert](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on); [GitHub](https://github.com/flotools/flotools)
- **How it reads Pro Tools.** Flo Tools depends on Pro Tools' UI element names, read through macOS accessibility. When Avid renames a control, the macro breaks. — [Production Expert](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on)
- **What Flo Tools announces:**
  - An "Inspector" uses single-letter keys to speak a track's mute, solo and record-enable states, inserts, sends, and input/output routing. K speaks input monitor status.
  - Session-wide reports say how many tracks are muted, soloed, record-enabled or selected, and which ones, without opening the Track List. They also report shown and hidden track counts.
  - Option+Cmd+Comma: "Speak Selected Clips".
  - Elastic Audio state is reported.
  - Distinct sounds mark when a task is running or the user must wait.
  - Option+Cmd+P opens and announces AudioSuite presets, and the bracket keys step through presets.

  — [Production Expert](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on)
- **Versions:**
  - 1.0 (2016)
  - 2023.6
  - 2026.8.2, announced 24 Sep 2026. This maintenance release fixes renamed UI elements and a stray peak-meter announcement, works with any Pro Tools install name, drops Pro Tools First and supports Pro Tools Intro.

  — [Production Expert](https://www.production-expert.com/production-expert-1/flo-tools-2026-pro-tools-accessibility-macros-ten-years-on)
- **macOS Tahoe workaround.** After launching Pro Tools, unload VoiceOver and restart it (VO+F5). — [PTAccess group](https://groups.google.com/g/ptaccess/c/D5eBsL-6iqw)
- **PTAccess.** The Pro Tools Accessibility Google Group is the main peer-support channel. — [PTAccess](https://groups.google.com/group/ptaccess)
- **Logic Pro, general standing.** "Widely regarded by accessibility practitioners as the most fully accessible DAW currently available", with all controls working with VoiceOver. Third-party add-ons: Logic Magician (macros and scripts) and Keyboard Ninja (key maps). — [KVR Audio, 22 May 2026](https://www.kvraudio.com/news/-66843)
- **Logic Pro 10.5 (2020) VoiceOver work.**
  - VoiceOver announces the state of the Direct Monitoring button in the Mixer.
  - A fix stopped channel strips staying selected while navigating with VoiceOver.
  - Plug-ins on a channel can be read by interacting with the channel strip (VO+Shift+Down, then VO+arrows).

  — [AppleVis 10.5 thread](https://www.applevis.com/forum/macos-mac-apps/logic-pro-x-version-105-out-many-enhancements-voiceover-users)
- **Logic Pro, 2025 user view.** An AppleVis editor says users can fully mix, master and mix in Dolby Atmos with Logic Pro and VoiceOver. The same thread says Logic is less accessible than REAPER, but usable. — [AppleVis 2025](https://applevis.com/comment/193704)

### Inferences
- Flo Tools is the macOS counterpart of OSARA's on-demand report hotkeys. It cannot do automatic consequence announcements as deeply as OSARA, because it reads the UI from outside and breaks when Avid renames controls.

### Gaps
- PTAccess as a separate tool (as opposed to the mailing list) was not confirmed.
- No source found on JAWS with Pro Tools on Windows. It is generally regarded as impractical, but that is unverified.
- How Pro Tools/VoiceOver speaks the counter or playhead position was not documented in fetched sources.
- No 2026 Logic Pro accessibility release notes were found.

## 6. Ableton Live 12, Studio One, Cubase/Nuendo/Dorico, Bitwig, FL Studio, Samplitude/Sequoia

### Takeaway
Ableton Live 12 is the main commercial DAW to have added native screen reader support, on macOS and Windows (2024/2025 cycle). It has speech options in an Accessibility submenu. Cubase is reported by a VoiceOver user in Oct 2026 as largely unreadable, with no Steinberg reply. No evidence of native screen reader support was found for Studio One, Bitwig, FL Studio or Samplitude/Sequoia.

### Cited Findings
- **Live 12 support and testing.** Live 12 supports screen readers on macOS and Windows through each OS's accessibility protocols. Ableton tests with VoiceOver on Mac and with NVDA, Narrator and JAWS on Windows. — [Ableton manual ch. 40](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation); [Ableton FAQ](https://help.ableton.com/hc/en-us/articles/11762577169948); [KVR 2026](https://www.kvraudio.com/news/-66843)
- **Live 12 speech options.** The Options > Accessibility submenu has "Speak Menu Commands", "Speak Minimum and Maximum Slider Values" and "Speak Time in Seconds". Info View help text is read when "Speak Help Text" is on: in the screen reader on Windows, or with VO+Shift+H / VoiceOver Utility on Mac. — [Ableton manual](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation); [Ableton FAQ](https://help.ableton.com/hc/en-us/articles/11762577169948)
- **Live 12 announcements.** Screen readers give feedback for each automation or modulation breakpoint edit. In Device View, each device is a navigable group. — [Ableton manual](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation)
- **Live 12 keyboard navigation:**
  - "Use Tab Key to Move Focus" must be enabled. Tab and Shift+Tab move between controls.
  - Ctrl+Tab (Option+Tab on Mac) moves to the same control on the neighbouring track.
  - Alt+0..7 (Option on Mac) switch views.
  - In Session View, arrows move between track headers, clip slots and scenes, and Enter launches.
  - In Arrangement View, Up/Down change track, Left/Right move in time, and +/- change the grid.
  - Alt+Up/Down cycle automation envelopes.

  — [Ableton manual](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation)
- **Live 12 unsupported or not optimized:**
  - Unsupported: browser tagging and filters, MPE editing in Clip View, Max for Live, some third-party plug-ins.
  - Not optimized: Wavetable modulation matrix, some Operator parameters, audio clip fade editing.
  - Control surface support varies by maker.

  — [Ableton manual](https://www.ableton.com/en/live-manual/12/accessibility-and-keyboard-navigation); [Ableton FAQ](https://help.ableton.com/hc/en-us/articles/11762577169948)
- **Cubase (macOS, VoiceOver).** In a forum post on 5 Oct 2026, a user reports:
  - "VoiceOver cannot identify a large part of the Cubase interface."
  - Control state is shown by colour only.
  - Focus, values and Browser items are not announced.
  - No Steinberg response was on the page.

  — [Steinberg forum](https://forums.steinberg.net/t/important-accessibility-request-for-cubase/1042862)
- **Coverage gap.** The KVR May 2026 accessibility roundup covers Logic, Ableton and NI but says nothing on Studio One, Cubase, Bitwig or FL Studio. — [KVR 2026](https://www.kvraudio.com/news/-66843)

### Inferences
- Live 12 uses a native accessibility-tree model: focus plus name, role and value. Speech comes from the screen reader as focus moves, plus a few options such as slider ranges and time in seconds. There is no OSARA-like layer of consequence hotkeys documented.

### Gaps
- No Live 12 manual text was found on how track arm/mute/solo, playhead position or meters are spoken. The manual page was read only up to 100k of about 117k characters.
- Studio One 6/7: the premise that it added native screen reader support was **not confirmed**. Searches found no PreSonus/Fender accessibility documentation.
- No sources were found for Bitwig, FL Studio, Samplitude/Sequoia or Dorico accessibility. Dorico's accessibility work is known anecdotally but was not verified here.
- No 2026 evidence was found of Steinberg third-party solutions for Cubase (for example OSC, Generic Remote or JAWS scripts).

## 7. Hardware control surfaces and helpers for access (Komplete Kontrol / NI Accessibility Helper, EUCON)

### Takeaway
Native Instruments gives spoken feedback for its keyboards and Maschine. It covers NKS plug-in browsing and parameters, and some DAW control (Logic, Live, experimentally REAPER). Version 2.0 of the NI Accessibility Helper shipped in August 2025.

### Cited Findings
- **How Komplete Kontrol speech works.**
  - Komplete Kontrol keyboards, through the Komplete Kontrol software, give speech output via the computer, and work in any DAW that hosts the plug-in.
  - In "Training Mode", every button press and parameter name is spoken without triggering it. Double-pressing Shift exits.
  - The activation shortcut differs by model (for example Shift+Mixer on S-Series MK2, Shift+Ideas on A-Series).

  — [NI support: activate accessibility](https://support.native-instruments.com/hc/en-us/articles/4417186378641-How-to-Activate-the-Komplete-Kontrol-Accessibility-Features); [NI accessibility page](https://www.native-instruments.com/en/specials/ni-accessibility-helper/)
- **NKS coverage.** Accessibility also works with third-party NKS-enabled plug-ins. — [NI accessibility page](https://www.native-instruments.com/en/specials/ni-accessibility-helper/)
- **NI Accessibility Helper 2.0 (Aug 2025):**
  - Spoken feedback for Kontrol S-Series MK3 and Maschine, with a training mode.
  - Integrates with Logic Pro and Ableton Live, and experimentally with REAPER.
  - Maschine 3.3.0 improved its integration.

  — [KVR 2026](https://www.kvraudio.com/news/-66843)
- **Related.** Audient interface apps and SSL have announced accessibility for blind users. These are interface/console apps, not DAWs. — [Audient](https://audient.com/?p=47622); [SSL accessibility](https://solidstatelogic.com/accessibility)

### Gaps
- Avid S1 / EUCON as an access tool for blind users: no sources found.
- Mackie Control and OSC as an access route, for example OSARA's "report changes made via control surfaces" option: only the OSARA option itself is documented above.
