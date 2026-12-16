# Weak points and gaps in braille display support in current screen readers

Research date: 2026-12-05. Evidence is mostly 2024-2026; older items are marked [OLD]. NVDA data comes from the GitHub tracker via `gh search issues --repo nvaccess/nvda --label component/braille --state open --sort comments` (run 2026-12-05). AppleVis pages returned HTTP 403 to direct fetch, so Apple claims rely on search snippets of AppleVis pages; treat their exact wording as unverified.

## Reliability: connection, auto-detect, disconnects, conflicts, freezes, speech/braille lag

### Takeaway
Connection robustness is a recurring, unresolved weak spot on every platform: NVDA has open driver-specific bugs (hot reconnect needs restart, HIMS keys dead after UAC, flaky HIMS auto-detect), Narrator has no Bluetooth braille at all and its braille install can break other screen readers, and iOS users report displays needing manual reconnection for years. Speech/braille synchronisation in continuous reading is not solved in NVDA.

### Cited Findings
- NVDA #13143 (open since 2021, 12 comments): if a USB Seika Notetaker is unplugged and replugged, NVDA does not reconnect; NVDA must be restarted (log: OSError WinError 1167). — [GitHub nvaccess/nvda#13143](https://github.com/nvaccess/nvda/issues/13143)
- NVDA #18894 (2025-09, open): with HIMS displays, after a protected screen such as UAC, all display keys stop responding until the display is reconnected or NVDA restarted; reporter says Freedom Scientific displays are not affected. — [GitHub #18894](https://github.com/nvaccess/nvda/issues/18894)
- NVDA #20737 (2026-08, open): HIMS 20-cell display over USB "does not always connect", NVDA tries COM6, reports no display and falls back to none; later "multiple models match" and defaults to Braille Sense; after connecting, the display "sometimes generates bursts of repeated input gestures". — [GitHub #20737](https://github.com/nvaccess/nvda/issues/20737)
- NVDA #21244 (2026-12, new): request for device-specific HID braille key mapping based on VID/PID, i.e. generic HID braille currently cannot map keys per model. — [GitHub #21244](https://github.com/nvaccess/nvda/issues/21244)
- NVDA #20738 (2026-08): NVDA launcher fails to start from a Firefox-based browser downloads window "when Windows braille support is installed" — evidence of conflict between Windows/Narrator braille stack and NVDA. — [GitHub #20738](https://github.com/nvaccess/nvda/issues/20738)
- NVDA #21030 (2026-10): Windows Calculator: loss of speech and braille. — [GitHub #21030](https://github.com/nvaccess/nvda/issues/21030)
- NVDA #20625 (2026-08): LibreOffice Writer: braille may stop following focus in a long table document. — [GitHub #20625](https://github.com/nvaccess/nvda/issues/20625)
- NVDA #20791 (2026-09, 10 comments): braille output blank in Audacity 4.0 although the internal BrailleBuffer holds correct text. — [GitHub #20791](https://github.com/nvaccess/nvda/issues/20791)
- NVDA #20569 (2026-07): low-level hwIo bug: "overlapped writes wait on the wrong object, and several I/O results go unchecked" — a plausible root cause class for flaky serial/USB display I/O. — [GitHub #20569](https://github.com/nvaccess/nvda/issues/20569)
- NVDA #20274 (2026-06, feature request): no way to keep braille and speech in sync during Say All; panning ahead makes speech jump to the next paragraph and stop. — [GitHub #20274](https://github.com/nvaccess/nvda/issues/20274)
- NVDA #6614 [OLD 2016, still open, 15 comments]: cannot drive multiple braille displays at once. — [GitHub #6614](https://github.com/nvaccess/nvda/issues/6614)
- Narrator: "Bluetooth support is not available when using your braille display with Narrator" (USB/serial only); Narrator braille requires a separate "Download and install braille" step and users of third-party readers may need to change the display driver. — [Microsoft Support: Chapter 8, Using Narrator with braille](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- AFB AccessWorld warns braille support for other Windows screen readers may be lost once Narrator braille support is installed [OLD, 2018-era article]. — [AFB AccessWorld](https://afb.org/aw/19/1/15164)
- JAWS: SAST support article documents loss of keyboard functionality with JAWS and HumanWare braille displays (undated KB). — [SAST KB](https://sastltd.zohodesk.eu/portal/en/kb/articles/jaws-loss-of-keyboard-functionality-with-jaws-and-humanware-braille-displays)
- JAWS 2026 advertises an improved HID braille driver with automatic detection and expanded default commands — implying prior gaps in HID auto-detection. — [Sight and Sound (JAWS 2026 notes)](https://www.sightandsound.co.uk/?p=147)
- iOS: an AppleVis user (2025) says a Focus display "has to be reconnected manually every hour or two", an issue "in place since iOS 16"; another user in a June 2025 thread reports no problems — inconsistent, anecdotal. — [AppleVis comment 195927](https://www.applevis.com/comment/195927); [AppleVis "iOS Braille Support in 2025 is an Absolute Mess"](https://applevis.com/comment/190576)
- iOS 18 beta 2 user report: very slow panning and ~30 s delay before display showed the screen (individual beta report). — [AppleVis forum](https://www.applevis.com/forum/apple-beta-releases/braille-screen-input-issue-ios-18-beta)

### Inferences
- A Grillo opportunity: automatic reconnect/hot-plug without restarting, robust handling across secure desktop/UAC transitions, and a clear "no display found / which model" UX. These are open NVDA bugs years old.
- Speech-braille synchronised reading (auto-pan follows speech, or speech follows pan) is an unfilled niche on Windows.
- Coexistence with the Windows/Narrator braille stack (HID braille, Windows braille drivers) must be designed in, not left to luck.

### Gaps
- No quantitative frequency data for disconnects per screen reader; evidence is issue-level and anecdotal.
- No 2023-2026 JAWS forum data on disconnects/freezes was retrieved (Vispero forums not searched successfully).
- Orca/BRLTTY reliability not covered in this pass.

## Presentation: verbosity, context, web, tables, wrap/panning, messages, cursor tracking, formatting

### Takeaway
The longest-standing, most-commented NVDA braille issues are presentation problems: no control over order of reported properties, no way to hide role/state, no braille row/column headers in Excel/tables, no font-attribute indication with dots 7/8, slow Word navigation, and messages behaving badly with live regions. These are mostly feature requests open 7-12 years.

### Cited Findings (NVDA open issues, label component/braille, sorted by comments)
- #7232 (2017, 31 comments, top of list): allow users to change the order in which object properties are reported in speech and braille. — [GitHub #7232](https://github.com/nvaccess/nvda/issues/7232)
- #7887 (2018, 12 comments): possibility to turn off displaying element status and type on braille. — [GitHub #7887](https://github.com/nvaccess/nvda/issues/7887)
- #4105 (2014, 19 comments): role-based braille mapper (customise how each role is shown). — [GitHub #4105](https://github.com/nvaccess/nvda/issues/4105)
- #7335 (2017): allow different object names for speech and braille. — [GitHub #7335](https://github.com/nvaccess/nvda/issues/7335)
- #6901 (2017, 21 comments): Excel column/row headers not displayed in braille; also #4195 (2014) headers to braille, #6587 (2016) improve braille in spreadsheets and tables, #18064 (2025, 12 comments) extend braille context with table/grid headers in browse and focus mode. — [#6901](https://github.com/nvaccess/nvda/issues/6901); [#6587](https://github.com/nvaccess/nvda/issues/6587); [#18064](https://github.com/nvaccess/nvda/issues/18064)
- #5266 (2015, 13 comments): MS Word table cell coordinates in braille sometimes lag. #4995 (2015, 16 comments): navigation through a Word document with the braille display is slow. — [#5266](https://github.com/nvaccess/nvda/issues/5266); [#4995](https://github.com/nvaccess/nvda/issues/4995)
- #7097 (2017, 15 comments): font attributes via dots 7/8; #14785 (2023): specify which document formatting properties are reported in braille; #4911 (2015): alignment and indentation on braille. — [#7097](https://github.com/nvaccess/nvda/issues/7097); [#14785](https://github.com/nvaccess/nvda/issues/14785)
- #1953 (2011, 16 comments): indicate selected state with dots 7 and 8. — [#1953](https://github.com/nvaccess/nvda/issues/1953)
- #8702 (2018, 24 comments): how to show undefined characters (⣿, ?, hex). #10634 (2019): non-visible characters shown on display. #9213 (2019, 18 comments): braille description of emoji. — [#8702](https://github.com/nvaccess/nvda/issues/8702); [#9213](https://github.com/nvaccess/nvda/issues/9213)
- #18769 (2025-08): with "Show messages: indefinitely", after an ARIA live region message, navigating with the display does not replace the message — the live-region text sticks over content. #20172 (2026-05): alert content only reported in speech, not braille. — [#18769](https://github.com/nvaccess/nvda/issues/18769); [#20172](https://github.com/nvaccess/nvda/issues/20172)
- Cursor / panning in editors: #17251 cannot move to last empty line with braille scroll keys in Notepad; #4221 (2014) multi-line edit field braille cell set inappropriately; #2757 (2012) enhance braille scroll in multiline controls; #4097 (2014) previous/next line outside text content. — [ecosyste.ms mirror listing #17251](https://issues.ecosyste.ms/hosts/GitHub/repositories/nvaccess%2Fnvda/issues); [#4221](https://github.com/nvaccess/nvda/issues/4221); [#2757](https://github.com/nvaccess/nvda/issues/2757)
- Word wrap: #20823 (2026-09) "clarify option names for Text wrap braille setting"; #18295 (2025) redefine word wrap for continuous-script languages. — [#20823](https://github.com/nvaccess/nvda/issues/20823); [#18295](https://github.com/nvaccess/nvda/issues/18295)
- Terminals: #20902 (2026-09, 22 comments) NVDA hang with lots of text sent to a terminal window (affects all output, braille included). — [#20902](https://github.com/nvaccess/nvda/issues/20902)
- UIA/XAML: #16163 (2024): cannot read name of XAML text objects in braille without "report navigator object". — [#16163](https://github.com/nvaccess/nvda/issues/16163)
- ARIA braille properties (aria-brailleroledescription/braillelabel) support: #11829 (2020) still open. — [#11829](https://github.com/nvaccess/nvda/issues/11829)
- Progress being made: open PR for automatic braille scrolling (late 2025/2026) and "Braille Essentials" add-on (fork of BrailleExtender) fills many presentation gaps via add-on. — [NVDA pulls](https://github.com/nvaccess/nvda/pulls); [nvda-users: Braille Essentials](https://groups.google.com/a/nvaccess.org/g/nvda-users/c/DtMKIvKcQz8)
- iOS: VoiceOver announcements sent to braille often appear uncontracted even when contracted is enabled (AppleVis iOS 18 summary, 2024). — [AppleVis iOS 18 summary](https://www.applevis.com/newsletter/ios-18-ipados-18-accessibility-summary-voiceover-braille-issues-improvements)

### Inferences
- Biggest design opportunity for Grillo: a configurable braille presentation layer (per-role templates, property order, abbreviation sets, hide role/state, separate braille-specific names) — the #1 most-commented NVDA braille issue is exactly this, open since 2017.
- Tables/spreadsheets: row/column header context in braille is a decade-old gap; doing it well (and in Excel/LibreOffice/Google Sheets) would differentiate.
- Message handling: non-destructive, queued messages that never trap the display (live regions, alerts) are both under-specified and buggy in NVDA.
- Formatting via dots 7/8 (bold/italic/underline, selection) is a long-standing request — the BrailleExtender/Braille Essentials add-on exists precisely because core lacks it.

### Gaps
- No systematic comparison data for JAWS presentation verbosity (JAWS has "structured mode" etc. but no 2023-26 complaint sources found).
- VS Code / Electron braille cursor tracking: no specific 2023-26 issue retrieved in this pass.

## Input: contracted braille input, commands, customisation

### Takeaway
Contracted input remains fragile: NVDA fails to accept contracted input in LibreOffice Writer (2026), has partial-chord commit bugs in HumanWare drivers, and liblouis back-translation errors; iOS Braille Screen Input became laggy after iOS 18 and iOS 26 drops characters typed on Perkins keyboards. TalkBack only got customisable display commands in v17.

### Cited Findings
- NVDA #21141 (2026-11, open): cannot input contracted braille into LibreOffice Writer with Brailliant BI 40X; works in Notepad. — [GitHub #21141](https://github.com/nvaccess/nvda/issues/21141)
- NVDA #20303 (2026-06): Brailliant BI 40X driver commits braille chord when a partial chord is released. — [GitHub #20303](https://github.com/nvaccess/nvda/issues/20303)
- NVDA #7678 [OLD 2017]: colon not translated properly with UEB grade 2 input. — [GitHub #7678](https://github.com/nvaccess/nvda/issues/7678)
- NVDA #21170 (2026-11): multi-cell Kannada characters fail during live back-translation with Orbit Reader 40. — [GitHub #21170](https://github.com/nvaccess/nvda/issues/21170)
- NVDA #20754 (2026-08): request to distinguish key presses from key repeats. — [GitHub #20754](https://github.com/nvaccess/nvda/issues/20754)
- NVDA #20951 (2026-10): gestures containing Alt (e.g. braille auto-scroll) close menus. — [GitHub #20951](https://github.com/nvaccess/nvda/issues/20951)
- NVDA #16642: input translation table option does not work with some displays (via search snippet). — [GitHub issues](https://www.github.com/nvaccess/nvda/issues)
- NVDA roadmap: #21177 proposes switching to louis-rs (Rust liblouis) through louis-py in 2028.1. — [GitHub #21177](https://github.com/nvaccess/nvda/issues/21177)
- iOS 18: Braille Screen Input "very laggy", one user says specifically with liblouis tables (April 2025). — [AppleVis comment 188146](https://applevis.com/comment/188146); [AppleVis comment 188155](https://applevis.com/comment/188155)
- iOS 26: "typed characters are sometimes missed when using a Perkins-style keyboard" — listed by AppleVis as a moderate regression (not present in iOS 18); workaround: type in the Braille Notes app of Braille Access; AppleVis suggests braille users may wish to hold off upgrading. — [AppleVis iOS 26 summary (via search snippet)](https://applevis.com/blog/ios-26-ipados-26-summary-voiceover-braille-issues-improvements?page=1)
- iOS 18 beta: BSI text not appearing in field until space typed; contracted-braille setting location changed. — [AppleVis thread](https://www.applevis.com/forum/apple-beta-releases/braille-screen-input-issue-ios-18-beta)
- TalkBack: customisable braille display commands only in TalkBack 17.0; select/copy/paste via display added in 14.0. — [TalkBack 17.0](https://support.google.com/accessibility/android/answer/17069786); [TalkBack 14.0](https://support.google.com/accessibility/android/answer/13769260)
- JAWS 2024 changed default between computer and contracted braille, causing configuration confusion (AppleVis thread, June 2024). — [AppleVis comment 171850](https://applevis.com/comment/171850)

### Inferences
- Contracted input that works the same in every edit control (including LibreOffice, Electron, web) via a robust insertion path is an achievable differentiator.
- Per-display, user-editable key mapping (incl. HID generic devices) is a real gap.

### Gaps
- No 2023-26 evidence retrieved about JAWS contracted input lag specifically (search returned nothing).
- Orca contracted input not researched.

## Language: non-English tables, Italian, mixed-language text

### Takeaway
Italian braille tables in liblouis (used by NVDA and also by JAWS) have been effectively unmaintained: the 6-dot table was untouched "since the early 2000s" and the 8-dot table's former maintainer has stepped away. A 2025 NVDA issue on Italian input bugs was fixed upstream in liblouis only in 2026. This is a concrete Italian-market opportunity.

### Cited Findings
- NVDA #18110 (2025-05, "Issues with Italian braille tables"): Italian 6-dot computer braille input mishandles capital sign (dots 4-6); Italian 8-dot input garbles words containing "h". — [GitHub #18110](https://github.com/nvaccess/nvda/issues/18110)
- In that thread, the former maintainer of the Italian 8-dot table writes he never touched the 6-dot table, which he believes "has been stuck since the early 2000s", that he no longer maintains braille tables and nobody has taken over the 8-dot one; he notes the 6-dot table was redone by a person working for the Italian JAWS localisation company, since JAWS also uses liblouis. — [GitHub #18110 comments](https://github.com/nvaccess/nvda/issues/18110)
- liblouis maintainer: it-it-comp6.utb "has not been touched for a very long time and does not seem to have had any contributions from Italians"; liblouis issue #1783 closed 2026-08-19, "6 dot part of this issue have been fixed in #1908". — [liblouis #1783](https://github.com/liblouis/liblouis/issues/1783)
- NVDA proposals for table registry generated from liblouis metadata (#20736) and Chinese segmentation/spacing (#20726, #18295) show CJK/continuous script issues being worked on; Japanese braille support requested since 2012 (#2736). — [#20736](https://github.com/nvaccess/nvda/issues/20736); [#2736](https://github.com/nvaccess/nvda/issues/2736)
- TalkBack initial braille languages were only UEB 1/2, Spanish, Arabic, Polish (13.0), later expanded. — [TalkBack 13.0](https://support.google.com/accessibility/android/answer/12345706?hl=en)
- macOS Sequoia added separate input/output tables (implies they were coupled before). — [AppleVis Sequoia](https://applevis.com/comment/174189)

### Inferences
- Grillo can own Italian braille quality: maintain/test it-it tables (6-dot literary, 8-dot computer), contribute upstream to liblouis, add automated round-trip tests.
- Mixed-language text: no screen reader evidence found of automatic table switching by language; likely a gap worth exploring.

### Gaps
- No Italian community (UICI, NVDA Italia lists) posts retrieved; search returned none. Recommend direct consultation with those lists.
- No source on automatic per-language braille table switching in any screen reader.

## Speech/braille independence and deafblind (braille-only) use

### Takeaway
Braille-only operation breaks at the edges: pre-boot (BitLocker), login/secure screens, installation, UAC transitions (HIMS keys die), and speech-only alerts. Narrator's braille at sign-in requires special setup; NVDA's logon-screen option has installer caveats.

### Cited Findings
- For deafblind users refreshable braille is the only way to interact with software [OLD NFB article]. — [NFB](https://nfb.org/node/7213)
- NVDA #20172 (2026-05): alert content only reported in speech. — [GitHub #20172](https://github.com/nvaccess/nvda/issues/20172)
- NVDA #18894: HIMS keys dead after UAC secure screen. — [GitHub #18894](https://github.com/nvaccess/nvda/issues/18894)
- NVDA user guide: some logon-screen options behave differently depending on installation path (portable vs launcher) per search snippet. — [NVDA User Guide](https://api.nvaccess.org/documentation/userGuide.html)
- Narrator manual includes a specific section for braille at the login screen, including making Narrator aware of serial displays before sign-in. — [Microsoft Support Ch. 8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- User report (May 2026): no speech or screen reader possible at the BitLocker prompt. — [AppleVis comment 208930](https://applevis.com/comment/208930)
- iOS 26 Braille Access: Live Captions do not work with FaceTime calls in Braille Access (relevant to deafblind users), no workaround. — [AppleVis iOS 26 summary](https://applevis.com/blog/ios-26-ipados-26-summary-voiceover-braille-issues-improvements?page=1)
- AppleVis' macOS Tahoe review states testers are not heavy braille users and had no information on how well braille works — braille testing coverage itself is thin. — [AppleVis Tahoe](https://applevis.com/blog/macos-tahoe-new-features-changes-improvements-bugs-blind-deaf-blind-low-vision-users)

### Inferences
- A "braille-first" design principle (every spoken event has a braille rendering; install, first run, secure desktop, login supported with braille only) would directly address deafblind users.
- Testing gap: even reviewers lack braille testers — Grillo could publish braille-only test protocols.

### Gaps
- No deafblind-organisation report (e.g. DeafBlind International, Lega del Filo d'Oro) found on screen reader braille in 2023-26.

## Multi-line and graphic tactile displays

### Takeaway
Multi-line support arrived only in 2025 via Monarch "terminal mode" (NVDA over USB, then Bluetooth beta; JAWS staged through late 2025). Users still report it is not efficient; graphics on DotPad/Graphiti/Canute are essentially out of screen reader scope.

### Cited Findings
- APH: Monarch gains multiline screen reader support; NVDA wrapped mode reflows text across lines; terminal mode with NVDA via USB, Bluetooth in NVDA beta. — [APH blog](https://www.aph.org/blog/a-historic-leap-monarch-gains-multiline-screen-reader-support-and-premieres-first-public-ebraille-book/)
- Freedom Scientific: official JAWS multi-line support anticipated Fall 2025; APH: JAWS terminal mode live on Monarch. — [FS blog](https://blog.freedomscientific.com/jaws-and-multi-line-braille-expanding-the-way-we-read/); [APH terminal mode JAWS](https://www.aph.org/blog/terminal-mode-goes-live-with-jaws-on-monarch/)
- AppleVis user (Aug 2025): screen reader support "for efficient and effective multiline use is not here yet". — [AppleVis comment 194551](https://applevis.com/comment/194551)
- Narrator has support pages for Canute (multi-line) display. — [Microsoft: Canute with Narrator](https://support.microsoft.com/en-au/windows/use-a-canute-braille-display-with-narrator-00c0e907-2400-45fe-856c-1604c062b29c)
- NVDA #4775 [OLD 2015, 18 comments]: support for HandyTech Active Tactile Control still open. — [GitHub #4775](https://github.com/nvaccess/nvda/issues/4775)

### Inferences
- Multi-line support today is mostly "wrap a single-line stream across N lines"; spatial layouts (tables in 2D, code indentation, graphics) are an open field.

### Gaps
- No evidence retrieved on DotPad/Graphiti screen reader integration in 2023-26.

## Platform-specific track records (VoiceOver, TalkBack, Narrator, JAWS, Orca)

### Takeaway
Apple: chronic regressions per major release and declining satisfaction; TalkBack: maturing fast since 2022 but late on basics; Narrator: no Bluetooth, separate install, conflicts; JAWS and Orca: little public 2023-26 evidence found.

### Cited Findings
- AppleVis 2024 report card: Apple's bug handling 3.2/5; 2025: satisfaction fell in almost all categories, bug handling 3.0, lowest score. — [AppleVis 2024 Report Card](https://www.applevis.com/comment/184759)
- AppleVis forum, 2025: "iOS Braille Support in 2025 is an Absolute Mess"; a user calls braille "the forgotten stepchild in VoiceOver". — [AppleVis thread](https://applevis.com/comment/190576)
- macOS Tahoe added Braille Access (notetaker-like) and Korean input; Sequoia separated input/output tables. — [AppleVis Tahoe](https://applevis.com/blog/macos-tahoe-new-features-changes-improvements-bugs-blind-deaf-blind-low-vision-users)
- TalkBack timeline: built-in braille in 13.0 (2022), USB HID in 13.1, copy/paste 14.0, auto-scroll 14.1, custom commands 17.0. — [Google blog](https://blog.google/products/android/braille-display-talkback/); [TalkBack 14.1](https://support.google.com/accessibility/android/answer/14252962); [TalkBack 17.0](https://support.google.com/accessibility/android/answer/17069786)
- Narrator: Windows 11 22H2 expanded display support; braille viewer added in August 2025; still no Bluetooth. — [Microsoft Support](https://support.microsoft.com/en-us/help/4004263)

### Inferences
- Every platform's braille is a second-class citizen to speech (bugs ship and linger). A screen reader treating braille as a first-class output with its own test suite is a clear positioning.

### Gaps
- JAWS (Vispero forums), Orca (GNOME GitLab), Reddit r/blind and Mastodon threads were not retrieved in this pass; Jonathan Mosen writing on braille not found.
