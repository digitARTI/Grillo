# Coordinator checks (2026-12-10)

## How OSARA speaks on Windows, and what Grillo does with it today
- OSARA source (github.com/jcsteh/osara, src/uia.cpp): it creates a hidden 1x1 window of class `REAPEROSARANotificationWND` ("Reaper OSARA Notifications") and speaks by calling `UiaRaiseNotificationEvent` with `NotificationKind_Other` and processing `NotificationProcessing_MostRecent` when the message must interrupt (cursor moves) or `NotificationProcessing_All` otherwise (uia.cpp:340-347). Auto mode disables UIA notifications only when JAWS (jhook.dll) or Dolphin is loaded (uia.cpp:314-338); there is an ext-state setting `uiaNotificationEvents` (0 off, 1 auto, 2 force). Fallback is MSAA/UIA value change on a fake focused control (uia.cpp:205-218).
- So Grillo ALREADY receives OSARA's speech: events.py:686-700 subscribes to UIA notifications and passes them to reader.py `_notification` (reader.py:584-594), REAPER being the foreground process.
- But three behaviours of Grillo degrade it (inferred from code, not tested live):
  1. The `processing` argument (MostRecent vs All) is ignored (events.py:689-697): every notice is spoken with `interrupt=False` (reader.py:579), i.e. queued after current speech. Holding an arrow to move the edit cursor would queue a stale list of positions instead of only the latest. NVDA honours MostRecent by interrupting.
  2. Dedup: the same text within REPEATED = 2.0 s is dropped (reader.py:94, 573-576). In REAPER, moving back and forth between two tracks, or pressing a "report position" key twice to get the second (different) report, or toggling to the same state again, can be silenced.
  3. Character echo fires on every printable key (audit): REAPER/OSARA, Audacity, StationPlaylist use single-letter shortcuts, so Grillo says the letter before OSARA's result.
- Same mechanism probably applies to any app that uses UIA notifications (Audacity 3.x uses wx accessibility and some notifications?, not verified).

## Live tests
- Reborn (Windows test PC) was at the logon screen on 2026-12-10 (only LogonUI in session 2, no explorer): live tests with real keys and UIA dumps of Audacity/REAPER were not possible. No audio/radio program is installed there. To be done after a design is chosen: install Audacity and the REAPER trial + OSARA on Reborn, dump the UIA tree (tools/diagnose_app.py exists in the repo for this) and record what Grillo says.

## User feedback
- The user, asked which programs users named, selected all four families (REAPER/Audacity; Pro Tools/Cubase/Studio One; DaVinci/Premiere; radio programs) without specifics on what failed.
