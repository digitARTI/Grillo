# Video editing with screen readers (blind and low-vision editors), state as of Dec 2026

Research notes. Scope: mainstream NLEs (DaVinci Resolve, Premiere Pro, Final Cut Pro, Vegas Pro, Shotcut, Kdenlive, CapCut, Camtasia), REAPER as a video editor with OSARA, command-line (ffmpeg), scripting/APIs, new blind-built editors, and AI description tools. About 20 tool calls; AppleVis pages returned HTTP 403 to the fetcher, so AppleVis material comes from search-result snippets only. Treat it as less verified than the fetched pages.

## 1. Screen reader support in mainstream video editors (what works, what is announced)

### Takeaway
No mainstream professional NLE is usable end to end with a screen reader. Adobe says outright that Premiere Pro "does not have support for a screen reader" (ACR, v24.5, June 2024). Vegas Pro's vendor says the same. DaVinci Resolve was rated largely unfocusable in a 2021 review. Final Cut Pro with VoiceOver is the only pro NLE that blind editors report using for real cuts, and the timeline is still the weak point. Shotcut is usable only if you avoid the timeline. Camtasia has the best vendor documentation. I found no evidence of any pro NLE announcing "clip under playhead" or in/out points in speech.

### Cited Findings

**Adobe Premiere Pro**
- Adobe ACR (VPAT 2.4 International Edition), Premiere Pro 24.5 for Windows, June 2024: 4.1.2 Name, Role, Value is rated "Does Not Support", with the remark "User interface components in most product functions do not provide programmatic name, role, state, or value information." 1.3.1 is also "Does Not Support". 2.1.1 Keyboard is "Partially Supports": "Most product functionality can be operated through a keyboard interface", with exceptions including Tab controls that can't be reached and no standard keyboard switching between the Import, Edit and Export pages. The report states that "The product does not have support for a screen reader" and that it is "inaccessible for users without vision." No screen reader is named. — [Adobe ACR Premiere Pro Win 2024](https://www.adobe.com/accessibility/compliance/adobe-premiere-pro-win-2024-acr)
- A matching Mac 2024 ACR exists; I did not open it. — [Adobe ACR Premiere Pro Mac 2024](https://www.adobe.com/accessibility/compliance/adobe-premiere-pro-mac-2024-acr)
- Earlier ACR, Premiere Pro 14.0.4 Windows (April 2020): "most structure and relationship information is not provided programmatically or in text." — [Adobe ACR Premiere Pro Win 2020](https://adobe.com/accessibility/compliance/adobe-premiere-pro-win-2020-acr.html)
- Export path: the Adobe Media Encoder ACR (July 2025, Mac, audited by Deque) reports that on the Export Settings page the screen reader reads static content in an order that does not match the visual order, and that table-like content is not marked up as a table. — [Adobe ACR Media Encoder July 2025 Mac](https://www.adobe.com/accessibility/compliance/media-encoder-july2025-mac-acr.html)

**DaVinci Resolve (Blackmagic)**
- Columbia Teachers College Digital Futures Institute, review dated June 2021: Resolve did not meet their accessibility requirements. "the majority of DaVinci Resolve's desktop application does not receive programmatic focus when navigating with assistive technology". Many functions were "not labeled or organized" accessibly. The reviewers note later updates are not reflected. — [Columbia DFI: DaVinci Resolve](https://www.tc.columbia.edu/digitalfuturesinstitute/learning--technology/individual-tool-pages/davinci-resolve)
- A blind JAWS user and developer names Premiere and Resolve as the "wall" he kept hitting: "Buttons without labels", "Timelines that exist only as visual elements", "Drag-and-drop workflows that assume you can see where you're dragging." (Demir Ajvazi, dev.to, posted 29 May, edited 23 Oct, year not shown on the page) — [dev.to: I'm blind, I built a professional video editor](https://dev.to/demirajvazi10max/im-blind-i-built-a-professional-video-editor-heres-why-3681)

**Final Cut Pro (VoiceOver, macOS)**
- Apple's accessibility report (VPAT) for Final Cut Pro 10.6 says it supports VoiceOver. — [Apple VPAT FCP 10.6 (PDF)](https://Support.apple.com/content/dam/edam/applecare/images/en_US/otherassets/accessibility/vpat_fcp_10_6.pdf)
- AppleVis, 2018 thread "Blind video editing: Using edit handles with voiceover?": the poster could not reach edit handles (for fades) with VoiceOver. Keyboard shortcuts work on the primary storyline but not reliably on connected clips. Effects "tend to kick in on the clip in the primary storyline and not where I want them to work." If you mark a range with I and O on a selected clip, connected clips (overlays, audio below the storyline) "don't seem to respond." Another commenter says FCP is possible "for many video editing functions" and that they have trained an organisation in blind video editing. (Snippets only; the page returned 403.) — [AppleVis: edit handles with VoiceOver](https://www.applevis.com/forum/macos-mac-apps/blind-video-editing-using-edit-handles-voiceover); [comment 216580](https://www.applevis.com/comment/216580)
- AppleVis 2024: a user asked for FCP tutorials for blind users and found none. They note that sighted tutorials "most likely won't keep Voiceover users in mind or use keyboard shortcuts." — [AppleVis: FCP tutorials for the blind](https://applevis.com/forum/macos-mac-apps/are-there-any-tutorials-final-cut-pro-blind)
- fcp.cafe points to "Unsightly Opinions", blind and low-vision editors who show how they edit in Final Cut Pro X. — [fcp.cafe accessibility](https://fcp.cafe/accessibility.md)
- James Rath, a blind YouTuber (Rev blog, 5 Aug 2018), moved through "VCR to Windows Movie Maker to iMovie to now Final Cut Pro." He later hired an editor because of scheduling, saying it is "nothing to be ashamed of." The article does not describe his screen-reader workflow. — [Rev: How a blind person makes a YouTube video](https://www.rev.com/blog/how-blind-person-makes-youtube-video)
- A comparable thread on Pro Tools (ptaccess list) says that announcing individual clips in a timeline would need "a significant change to how the timeline is represented" for VoiceOver. This is Pro Tools, not FCP, but it is the same macOS timeline-exposure problem. — [ptaccess: clip name announcements](https://groups.google.com/g/ptaccess/c/ziI_fLHNz9s/m/XkC8VUlJAAAJ)

**Vegas Pro (MAGIX/VEGAS)**
- MAGIX VPAT: Vegas Pro does not "include a built-in screen-access technology" for blind users. — [MAGIX VPAT Vegas Pro](https://www.magix.com/ca/support/technical-support/voluntary-product-accessibility-templates/vegas-pro)
- One user on the Vegas forum reports that the timeline can be focused by keyboard (Alt+0) and that the program can be used as an audio editor without looking. This is one user's report, not an official claim. — [Vegas forum: Vegas Movie Studio for blind people](https://www.vegascreativesoftware.info/us/forum/vegas-movie-studio-for-blind-people--117790)

**Shotcut**
- The official Shotcut account posted "A Guide for Blind Users" on 16 Sep 2019 (Shotcut version not stated). It calls the timeline "the least accessible part of the Shotcut UI" and says to skip it. Its workflow:
  - Ctrl+O opens a file in the Source player.
  - Left and Right arrows step through the clip, with "Scrub Audio" blips as the only audio feedback.
  - I and O set in and out.
  - Shift+A adds the trimmed clip to the playlist.
  - Escape plays the playlist.
  - Export defaults to the playlist (check the "From" combo box).

  Limitations it lists: showing a panel does not move focus to it, and some files give no scrub audio. It suggests the screen reader's object or UI search to find a panel's title. It says nothing about speech announcements. — [Shotcut forum: A guide for blind users](https://forum.shotcut.org/t/a-guide-for-blind-users/13213)
- Other Shotcut forum threads are mixed. A blind Mac user found it fairly accessible but reported that VoiceOver announced what buttons do instead of activating them. Another user says it is "not as accessible as it should be." (Snippets) — [Shotcut forum: accessibility for the visually impaired](https://forum.shotcut.org/t/accessibility-for-the-visually-impaired/48171); [features for disability](https://forum.shotcut.org/t/features-in-shotcut-to-help-with-disability-problem/32037)

**Camtasia (TechSmith)**
- TechSmith publishes a guide to using Camtasia accessibly. It says buttons and links have text alternatives and that keyboard navigation uses Tab, Shift+Tab and the arrow keys. The Camtasia 2024 VPAT 2.5 bases conformance on the Windows version. — [TechSmith: guide for using Camtasia accessibly](https://www.techsmith.com/learn/tutorials/academy/guide-for-using-camtasia-accessibly/); [Camtasia 2024 VPAT 2.5 (PDF)](https://assets.techsmith.com/docs/Camtasia-2024-VPAT-2.5.pdf)

**CapCut**
- An AppleVis thread asks whether CapCut on iOS is accessible with VoiceOver. I could not read its content (403). — [AppleVis: Is CapCut accessible with VoiceOver on iOS?](https://applevis.com/comment/186693)

**Microsoft Clipchamp (not in the brief, but relevant)**
- Microsoft has a support article, "Basic tasks to create a video in Clipchamp using a screen reader", so it is one of the few consumer editors with an official screen-reader guide. — [Microsoft Support: Clipchamp with a screen reader](https://support.microsoft.com/en-gb/topic/basic-tasks-to-create-a-video-in-clipchamp-using-a-screen-reader-f35ecf94-b054-41ff-ba25-5111d46616a5)
- Google has a help page, "Edit videos with a screen reader" (Google Vids). — [Google Support](https://support.google.com/docs/answer/15003436)

### Inferences
- Pro NLEs fail in the same places. Custom-drawn timelines expose no clip objects, so a screen reader cannot report the clip under the playhead, in/out points or selection. Media pools and export dialogs are partly reachable through standard controls, with inconsistent labelling.
- Blind users work around this by avoiding the timeline: single-clip or playlist editing (Shotcut), primary-storyline-only edits (FCP), audio-first tools (REAPER), or handing visual polish to sighted editors.

### Gaps
- Kdenlive: I found no accessibility information. As a Qt/KDE app it could in principle expose AT-SPI or UIA, but that is unverified.
- No current (2025–2026) published test of DaVinci Resolve 19/20 with NVDA or VoiceOver. The Blackmagic forum yielded no accessibility thread in search.
- I found no documented VoiceOver speech strings for FCP 10.7/11 (for example what is spoken when the playhead moves). Apple's VPAT dates from 10.6 (2021).
- CapCut desktop and mobile accessibility is unverified.
- I found nothing on Premiere's UXP panels as a possible accessible layer.

## 2. REAPER as a video editor (with OSARA)

### Takeaway
REAPER with OSARA is the most mature screen-reader route to real video edits, because video items behave like audio items. Splitting, moving, fades, crossfades and time selection are all spoken through OSARA. The weak spot is the Video Processor (titles, zoom, opacity, pan), which the wiki calls "not 100% accessible." Rendering to MP4 works through the ffmpeg/libav encoder.

### Cited Findings
- The REAPER Accessibility Wiki page "Ideas for video editing" (last edited 2 Feb 2025) was tested with REAPER 7.32 on Windows with NVDA.
  - Setup: install 64-bit VLC and FFmpeg 4.4 DLLs (required for REAPER 6.43 and later) into UserPlugins, then check them with "Show decoder information".
  - Settings: set Preferences > Video to "OpenGL - Automatic (preferred)", set the ruler to time, and enable the video window under View so sighted helpers can watch.
  - "Basic video editing in reaper works exactly the same way as in audio editing", including split, move, copy and crop to time selection. Ctrl+J (Cmd+J on Mac) jumps to a typed time.
  - Video Processor presets: "basic helpers: item fades affect video" for fades, "overlay: text/timecode" for titles (edit the text in the code box, then Ctrl+S, then Esc), and "basic helpers: track zoom/opacity/pan". Parameters are changed through OSARA's parameter list with Page Up and Page Down, because edit boxes give impractical values. Envelopes with square points show and hide titles. Automating mute switches between camera angles; the top track wins.
  - Rendering, method 1: an MKV intermediate with HUFFYUV video and 24-bit PCM audio, then encoding in HandBrake.
  - Rendering, method 2: "Video (ffmpeg/libav encoder)" with QT/MOV/MP4. The defaults are 1920×1080, 30 fps, MPEG-2 and 2048 kbps; use at least 8192 kbps for social media.
  - Recommended minimum: REAPER 7.12, for performance. Muting tracks can flash blank frames in playback, but not in renders.

  — [REAPER Accessibility Wiki: Ideas for video editing](https://reaperaccessibility.com/wiki/Ideas_for_video_editing)
- OSARA (James Teh and contributors) runs on Windows and Mac. Its developers recommend the latest SWS extension. — [OSARA on GitHub](https://www.github.com/jcsteh/osara)
- A blind couple on Mac edited basic cuts in REAPER. "as soon as social media required visual work—adding text or subtitles on screen, turning horizontal videos into vertical clips" it was no longer enough. They transcribe footage with Whisper and read the transcript with VoiceOver. (AppleVis snippet) — [AppleVis: How we edit videos as a blind couple on Mac](https://applevis.com/forum/mac/how-we-edit-videos-blind-couple-mac-audio-text-vertical-clips-ai-workflow)

### Inferences
- What is spoken in REAPER follows OSARA's audio behaviour: cursor position, item names and selection, time selection start and end, and envelope points. The wiki does not list video-specific speech. Nothing tells the user what is visually on the frame.

### Gaps
- No documented OSARA announcements specific to video items (for example frame-accurate position at the video frame rate).
- Behaviour on Mac with VoiceOver is unverified; the wiki tested Windows and NVDA.

## 3. Command line (ffmpeg) and blind-built accessible editors

### Takeaway
Research on blind and low-vision creators lists REAPER and FFmpeg among the tools they already use. Since 2025 a wave of blind-built accessible editors has appeared, mainly for Apple platforms and Windows: EVD, zEdit and Ultra Creative Suite. They expose timelines as lists, add Whisper transcription, and offer AI scene description.

### Cited Findings
- The AVscript paper (text-based video editing for BLV creators, Mina Huh et al.) says the tools these creators use include REAPER and FFmpeg, a command-line tool. The fetched PDF could not be parsed; the claim comes from the search snippet. I believe the venue is CHI 2023, but I did not verify it. — [AVscript paper (PDF)](https://minarainbow.github.io/assets/pdf/AVscript-tagged.pdf)
- EVD ("accessible video editor" in Turkish) is by Engin Yılmaz and is free and VoiceOver-accessible. He built it because he never felt as at home in a video editor as in an audio editor or word processor. It covers moving through a video and cutting, copying or deleting a selection. Optional on-device Whisper models provide transcription, text search and subtitle generation. Basic editing needs no account or API key. AppleVis tested version 1.1.0 on iPhone and iPad. — [AppleVis: EVD](https://applevis.com/apps/ios/photo-video/evd-accessible-video-editor); [AppleVis: Why I started building EVD](https://applevis.com/comment/223093)
- zEdit is by Meric Karaca (ZeroVisionLabs) and runs on iOS/iPadOS 17+, Mac (M1 and later, macOS 14+) and visionOS. The latest version on the App Store page was 7.9.8 (date not shown). It is billed as "The Fully Accessible Video and Audio Editor Built for Blind Users." It offers timeline editing, subtitles, AI Description and a paid "On-Device Visual Description" add-on. Export choices include original resolution, 4K and lower, and audio-only. It is free with in-app purchases from $5 to $100. The page says "Not verified for macOS." — [App Store: zEdit](https://apps.apple.com/app/zedit/id6768833999)
- Ultra Creative Suite is by Demir Ajvazi, a JAWS user. It is a GPL-3 Windows editor whose timeline is a native Win32 ListView, so JAWS and NVDA read each clip's name, type, duration, position and an AI-generated audio description. "Every action is announced by the screen reader" through live regions. It uses FFmpeg for rendering and a local Ollama model. — [dev.to](https://dev.to/demirajvazi10max/im-blind-i-built-a-professional-video-editor-heres-why-3681); [dev.to: Reviving Ultra Creative Suite](https://dev.to/demirajvazi10max/reviving-ultra-creative-suite-the-first-fully-accessible-video-editor-for-blind-users-286l)

### Inferences
- The pattern that works for blind editors is a timeline as a list of clips, each with a time position and description, plus a transcript as the editing surface, with ffmpeg doing the actual rendering.

### Gaps
- I found no named blind YouTuber publicly documenting a pure-ffmpeg workflow. The search found none, though the AVscript paper implies it exists.

## 4. Scripting and interchange APIs that could give access

### Takeaway
DaVinci Resolve's Python and Lua API exposes the playhead and timeline items, and it can run headless with `-nogui`. That makes it the best candidate for an external accessible front end. I found no accessibility-specific project built on it. I could not verify details for Premiere ExtendScript/UXP, FCPXML or OpenTimelineIO in this pass.

### Cited Findings
- In the Resolve API, `timeline.GetCurrentTimecode()` returns the playhead position as a string, and `SetCurrentTimecode()` moves it. Forum threads also discuss `SelectedTimelineItems()`. Resolve can be launched headless with `-nogui` "and the various scripting APIs will continue to work." The official reference is under Help > Documentation > Developer. — [Blackmagic forum: SetCurrentTimecode and SelectedTimelineItems](https://forum.blackmagicdesign.com/viewtopic.php?p=1033146); [Resolve API readme (unofficial mirror)](https://resolvedevdoc.readthedocs.io/en/latest/readme_resolveapi.html)
- Caveats from the forum: you have to convert timecode to frames yourself, drop-frame adds complexity, and timelines with fractional frame rates were reported as integers by the API. — [Blackmagic forum: Creating Scripts for DaVinci Resolve](https://forum.blackmagicdesign.com/viewtopic.php?p=1131818)
- A third-party MCP server (resolve-claude-mcp) exposes a `get_current_timecode` tool. This shows LLM agents can already drive Resolve through its API. — [Glama: resolve-claude-mcp get_current_timecode](https://glama.ai/mcp/servers/barckley75/resolve-claude-mcp/tools/get_current_timecode)

### Inferences
- An accessible layer could read the playhead, enumerate timeline items per track, and announce which items overlap the playhead using these APIs. That would be possible with Resolve's API, but I found no evidence anyone has built it for blind users.

### Gaps
- Premiere ExtendScript and UXP: not researched in sources (no fetch).
- FCPXML export as a readable, editable text timeline, and OpenTimelineIO as a neutral text model: no blind-user sources found.
- No sources on whether Resolve's free edition allows external scripting in 2026. It historically required Studio for external scripts; unverified here.

## 5. AI description tools and audio-description workflows

### Takeaway
Still-image AI description is mainstream: JAWS Picture Smart AI since March 2024, Be My AI, and NVDA add-ons. For video, the NVDA add-on Vision Assistant Pro (Gemini) added generation of audio descriptions for videos as SRT and MP3 in mid-2026. zEdit and Ultra Creative Suite build AI description into the editor. I found no official video-description feature in JAWS or Be My AI.

### Cited Findings
- JAWS Picture Smart AI arrived in the March 2024 JAWS update (via the Early Adopter Program). It describes a submitted photo in the Results Viewer. Freedom Scientific's training page dated 27 March 2026 still covers it. — [Freedom Scientific: Picture Smart AI](https://www.freedomscientific.com/?p=12531); [Picture Smart AI: How we got here](https://blog.freedomscientific.com/picture-smart-ai-how-we-got-here/); [JAWS 30th anniversary training](https://www.freedomscientific.com/?p=12909)
- Henshaws compared description tools and found Picture Smart AI uses Claude and ChatGPT, and Be My AI uses ChatGPT with follow-up questions. — [Henshaws: AI in Action](https://www.henshaws.org.uk/hints-and-tips/ai-in-action-a-practical-comparison-of-image-description-tools/)
- A University of Maryland study found Be My AI often buries useful answers in long descriptions. — [Digital Trends on UMD study](https://digitaltrends.com/cool-tech/ai-apps-blind-users-umd-study)
- Vision Assistant Pro is a free, open-source NVDA add-on that uses Google Gemini with your own API key. A July 2026 developer post says a new version generates audio descriptions for videos in SRT and MP3. Users describe YouTube videos with it. (AppleVis snippets) — [AppleVis: Vision Assistant Pro](https://www.applevis.com/comment/200348); [comment 210259](https://applevis.com/comment/210259)
- AI Content Describer is an NVDA add-on for images and controls, using OpenAI or Gemini. Users say Gemini is cheaper and OpenAI more accurate. — [GitHub: AI-content-describer](https://github.com/cartertemm/AI-content-describer); [AppleVis thread](https://www.applevis.com/forum/windows/nvda-ai-contents-describer-addon)
- Audio-description research and tools:
  - DescribePro: collaborative human-AI audio description, 2025. — [arXiv 2508.01092](https://arxiv.org/html/2508.01092v1)
  - ADCanvas: accessible, conversational audio description, 2026. — [arXiv 2602.07266](https://www.arxiv.org/pdf/2602.07266)
  - Northeastern, June 2025: AI video accessibility for blind users. — [Northeastern news](https://news.northeastern.edu/2025/06/27/video-accessibility-blind-users-ai)
  - AFB blog on Gemini 2.5 video description. — [AFB blog](https://afb.org/blog/entry/video-description-gemini-2-5)
  - ViddyScribe: a Gemini-based audio description generator. — [Chrome developers blog](https://developer.chrome.com/blog/video-accessibility-gemini-competition.md.txt)
  - Binclusive Content Studio: AI audio description, announced on AppleVis. — [AppleVis](https://applevis.com/comment/208177)

### Inferences
- Blind editors' current verification loop is: transcribe with Whisper, describe frames or clips with a Gemini- or GPT-based tool, and get sighted review for final visual checks. The AI piece is moving into the editors themselves (zEdit, Ultra Creative Suite) and the screen readers (Vision Assistant Pro).

### Gaps
- Seeing AI's video or scene features, and VoiceOver's own AI descriptions in macOS 26, were not researched.
- I found no rigorous evaluation of AI description accuracy for editing decisions such as framing, black frames or caption overlap.
- The recurring complaints from r/Blind and blind YouTubers were only partly captured: the timeline is visual-only, buttons are unlabeled, drag-and-drop, no tutorials, and connected clips ignore shortcuts. AppleVis thread bodies were blocked (403), so there are few direct quotes.
