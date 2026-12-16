# Hardware and driver layer: braille displays for a Windows screen reader in Python (Grillo, GPL-3.0)

Research date: 2026-12-05. Sources were read directly where possible: NVDA master on GitHub, BRLTTY master on GitHub, Microsoft support pages, Windows Insider coverage. NVDA and BRLTTY source headers carry 2025-2026 copyright years, so the code described here is current.

## 1. The HID Braille standard (usage page 0x41)

### Takeaway
HID usage page 0x41 "Braille Display" was agreed in 2018 by Microsoft, Google, Apple and AT vendors. It defines rows of 6- or 8-dot cells, a cell count, three router-key sets, a Perkins keyboard (dots 1-8 plus three spaces), panning and rocker keys, a joystick and a d-pad. Rows are defined, so multi-line displays are possible in principle. NVDA ships a mature pure-Python driver for it over hid.dll, still labelled "experimental". Windows itself only began handling HID braille natively in Narrator through 2026 Insider builds. For a Python screen reader this is the cheapest driver to write first and the one that matters most in the future.

### Cited Findings
- NVDA's user guide describes the standard as "agreed upon in 2018 by Microsoft, Google, Apple and several assistive technology companies including NV Access". It calls NVDA's driver experimental, and its stated aim is to remove the need for manufacturer-specific drivers. — [NVDA User Guide, Standard HID Braille displays](https://download.nvaccess.org/documentation/userGuide.html#HIDBraille)
- Usages on page 0x41:
  - Structure: 0x01 Braille Display, 0x02 Braille Row, 0x03 8 Dot Braille Cell, 0x04 6 Dot Braille Cell, 0x05 Number of Braille Cells, 0x06 Screen Reader Control, 0x07 Screen Reader Identifier.
  - Routing: 0xFA-0xFC Router Set 1-3, 0x100 Router Key, 0x101 Row Router Key.
  - Keyboard: 0x200 Braille Buttons, 0x201-0x208 Braille Keyboard Dot 1-8, 0x209/0x20A/0x20B Space / Left Space / Right Space.
  - Control groups: 0x20C-0x20F Face / Left / Right / Top Controls.
  - Navigation: 0x210-0x214 Joystick Center/Up/Down/Left/Right, 0x215-0x219 D-Pad, 0x21A/0x21B Pan Left/Right, 0x21C-0x21E Rocker Up/Down/Press.

  — [hut crate (HID Usage Tables mirror), BrailleDisplay enum](https://docs.rs/hut/latest/hut/enum.BrailleDisplay.html)
- NVDA's `hidBrailleStandard.py` (copyright 2021-2026 NV Access and Leonard de Ruijter, "GPL version 2 or later" as modified by the NVDA license) works as follows:
  - **Finding the cells:** it looks for output value caps whose link collection is a BRAILLE_ROW and whose usage is a cell, with a nonzero ReportCount. The number of such caps gives `numRows` and ReportCount gives `numCols`. It rejects displays whose rows differ in length.
  - **Cell count:** it reads NUMBER_OF_BRAILLE_CELLS from input reports and updates numCells from it.
  - **Writing:** cells are grouped by ReportID. The driver builds one output report per ReportID with `HidP_SetUsageValueArray` and writes it.
  - **Input:** pressed buttons are tracked by data index. A gesture fires on key release, so the whole chord is captured. Dot usages become a dots bitmask plus a space flag. ROUTER_SET_1 indexes become routing cells.
  - **Gaps in the driver:** ROUTER_SET_2 and ROUTER_SET_3 are defined but not handled. Reserved cells are supported only on single-row displays.

  — [NVDA source: brailleDisplayDrivers/hidBrailleStandard.py](https://github.com/nvaccess/nvda/blob/master/source/brailleDisplayDrivers/hidBrailleStandard.py)
- NVDA's `hwIo/hid.py` (copyright 2015-2026, GPL-2.0-or-later) is the low-level layer:
  - **Opening the device:** CreateFile with FILE_FLAG_OVERLAPPED. Share mode is 0 when `exclusive=True`, which is the default, so other processes are locked out.
  - **hid.dll calls:** HidD_GetPreparsedData, HidP_GetCaps, HidP_GetButtonCaps, HidP_GetValueCaps, HidP_GetUsages, HidP_GetData, HidP_SetUsageValueArray, and HidD_GetFeature/HidD_SetFeature.
  - **Output reports:** sent with `HidD_SetOutputReport` rather than WriteFile, because WriteFile "may freeze with some USB HID implementations".

  — [NVDA source: hwIo/hid.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/hid.py)
- An NVDA commit describes how detection decides a device is HID braille: Windows checks whether `HIDP_CAPS.UsagePage` of the top-level collection is 0x41, and such devices can use the generic driver instead of a vendor OS driver. — [semanticdiff view of nvaccess/nvda commit 00cd67b](https://app.semanticdiff.com/gh/nvaccess/nvda/commit/00cd67b737bc5b23a6f5e31cf28110b64ebf2fee)
- Apple publishes a "Braille HID reference for connecting to Apple platforms" built on the same page. It covers cell count, buttons, Perkins keys and router keys. I could not retrieve the body. — [Apple Developer](https://developer.apple.com/documentation/accessibility/braille-hid-reference-for-connecting-to-apple-platforms)
- **Displays with HID braille:**
  - NVDA guide: the VarioUltra and Pronto! use HID. The Refreshabraille, Orbit Reader 20 and Orbit Reader 40 "can use HID if configured appropriately". — [NVDA User Guide, Baum/HumanWare/APH/Orbit](https://download.nvaccess.org/documentation/userGuide.html)
  - Windows Insider coverage names the Orbit Reader 20, Orbit Slate 340, Freedom Scientific Focus 40 and APH Mantis Q40 as HID-compatible examples. — [WindowsForum 2026 accessibility recap](https://windowsforum.com/news/windows-11-accessibility-2026-braille-setup-narrator-math-and-per-monitor-magnifier.455180/)
- **Problems in practice:**
  - NVDA issue #13153: on Windows 11, auto-detect alternated between the generic HID driver and the Brailliant driver for the Mantis Q40 and Brailliant. The workaround was to pick a driver explicitly. — [nvaccess/nvda#13153](https://github.com/nvaccess/nvda/issues/13153)
  - A forum user reports NVDA defaulting to HID instead of the Mantis/Brailliant driver. — [nvda.groups.io thread](https://nvda.groups.io/g/nvda/topic/mantis_and_focus_won_t_work/102896442)
- **Windows native HID braille, 2026:**
  - Experimental build 26300.8497 (May 2026) added "HID braille display plug-and-play support": connect over USB and read, or pair Bluetooth displays in Settings. — [Microsoft Learn, Insider Experimental Build 26300.8497](https://learn.microsoft.com/en-nz/windows-insider/release-notes/experimental/preview-build-26300-8497)
  - Builds 28020.2539 (Beta, 26H1) and 28120.2546 (Experimental, July 2026) added HID braille during setup (OOBE) over USB. — [Windows Insider blog, Build 28120.2546](https://blogs.windows.com/windows-insider/2026/07/21/announcing-windows-11-insider-preview-build-28120-2546-for-experimental-26h1/); [Pureinfotech](https://pureinfotech.com/build-28020-2539-windows-11-26h1/)
  - The recap says HID displays now "work without extra drivers" in Narrator. — [WindowsForum](https://windowsforum.com/news/windows-11-accessibility-2026-braille-setup-narrator-math-and-per-monitor-magnifier.455180/)

### Inferences
- A HID braille device is a normal HID collection under hidclass.sys. Any user-mode process can open it with CreateFile and hid.dll, with no vendor driver. So a pure ctypes implementation, as in NVDA's hwIo/hid.py, works on Windows 10 and 11 without native extensions. The `hidapi` Python package is an alternative, but parsing value caps needs HidP_* calls, which hidapi does not expose. ctypes on hid.dll is the better fit.
- Exclusive access is the main conflict. NVDA opens HID braille with share mode 0, and Narrator's new native HID support will compete for the same device. Grillo should:
  - open with FILE_SHARE_READ|WRITE where it can, or release the device on request;
  - handle ERROR_SHARING_VIOLATION gracefully ("display in use by another screen reader").
- Screen Reader Control (0x06) and Screen Reader Identifier (0x07) appear meant for arbitrating between screen readers. NVDA's driver defines them but the summary does not show it using them for arbitration.
- Multi-line: the descriptor model supports several BRAILLE_ROW collections, and NVDA renders rows. Multi-line displays such as the Monarch or Dot Pad use their own drivers in NVDA.

### Gaps
- I could not reach the USB-IF HUT PDF text or the HUTRR78 review request. There is no authoritative list of which usages are mandatory.
- There is no authoritative list of every manufacturer and model that implements page 0x41. Help Tech, Eurobraille and HIMS HID-standard status is unconfirmed.
- I could not confirm from a primary source whether stable Windows 11 (non-Insider, 25H2) already ships native HID braille, or how Narrator arbitrates HID ownership with NVDA or JAWS.

## 2. Proprietary protocols, connection types and vendor drivers

### Takeaway
Most displays used in Italy still need vendor protocols. Some of those also need vendor USB drivers: Freedom Scientific Focus, HIMS, Papenmeier, Seika v3-5, older Baum USB, Brailliant in "HumanWare" mode, BrailleNote Apex. Others work driverless over HID-class or CDC/USB-serial: Help Tech, ALVA BC6, Eurobraille, Brailliant in OpenBraille mode, Orbit in HID mode. Bluetooth is almost always classic SPP, which appears as a virtual COM port, or Bluetooth HID.

### Cited Findings
NVDA user guide per family (source: [NVDA User Guide, Supported Braille Displays](https://download.nvaccess.org/documentation/userGuide.html), section text fetched from [user_docs/en/userGuide.md](https://github.com/nvaccess/nvda/blob/master/user_docs/en/userGuide.md)):

| Family | Connections | Vendor driver | Notes |
|---|---|---|---|
| Freedom Scientific Focus / PAC Mate | USB, Bluetooth | Required: Freedom Scientific Focus Blue driver | Driver covers all Focus and PAC Mate models |
| Optelec ALVA BC640/680 | USB, Bluetooth | None | Bluetooth pairing via the ALVA utility can break detection; pair through Windows instead. Recent firmware has "HID keyboard simulation", toggled by a gesture |
| Help Tech (formerly Handy Tech) | USB, serial, Bluetooth | Not stated | Most models. Braillino, Bookworm and Modular firmware ≤1.13 dropped |
| Baum / HumanWare / APH / Orbit | USB, Bluetooth, serial | Required over USB for non-HID devices | |
| HumanWare Brailliant BI/B | USB, Bluetooth | Required over USB only in "HumanWare" protocol mode; none in "OpenBraille" mode | APH Mantis Q40, Chameleon 20, BrailleOne, BrailleNote Touch v2 and NLS eReader use the Brailliant HID protocol ([NVDA PR #10830](https://github.com/nvaccess/nvda/pull/10830)) |
| HIMS (Braille Sense, EDGE, Smart Beetle, Sync Braille) | USB, Bluetooth | Required over USB: HIMS USB driver | On Windows 11, where that driver cannot be installed, the HIMS WinUSB package is an alternative |
| Seika v3/4/5/80 | | Required | No auto-detect |
| Seika Notetaker (MiniSeika, V6, V6Pro) | USB, Bluetooth | None | Auto-detect supported |
| Papenmeier BRAILLEX (Trio, Live) | USB, Bluetooth | Latest Papenmeier USB driver; a driver option can break loading | No auto-detect |
| Papenmeier older models | Serial only | | |
| HumanWare BrailleNote Apex | USB | Required: HumanWare driver | Auto-detected |
| Eurobraille Esys / Esytime / Iris | | | Auto-detected |
| Nattiq nBraille | | | Auto-detected |
| NLS eReader Zoomax | | Windows installs the CH340 USB-serial driver automatically; manual install possible | |

Displays NVDA auto-detects in the background: Help Tech, Baum/HumanWare/APH/Orbit, Brailliant BI/B, BrailleNote, SuperBraille, ALVA 6, HIMS, Eurobraille Esys/Esytime/Iris, Nattiq nBraille, Seika Notetaker, Caiku Albatross, NLS eReader Zoomax, and any Standard HID display. Dot Pad auto-detect is off by default because it uses generic USB IDs.

Other references:
- BRLTTY has driver codes for about 45 families. Among them: al Alva, bm Baum (Refreshabraille, Orbit, NLS eReader Zoomax, NBP B2G), eu EuroBraille, fs FreedomScientific, hm HIMS, ht HandyTech/HelpTech, hw HumanWare (APH Chameleon, Mantis, NLS eReader), ic Inceptor/Innovision, pm Papenmeier, sk Seika, vo Voyager, dp DotPad, cn Canute, mt Metec, np NinePoint. — [BRLTTY Documents/brltty.conf.in](https://github.com/brltty/brltty/blob/master/Documents/brltty.conf.in)
- Microsoft's Appendix C list of Narrator-supported displays mirrors BRLTTY's driver families. It includes:
  - Handy Tech: Active Braille, Active Braille S, Activator, Actilino, Active Star 40, Basic Braille, Braille Star, Modular Evolution.
  - EuroBraille: Esys 12/24/40/64/80, Esytime, Iris.
  - Freedom Scientific: Focus 1, 14, 40, 80.
  - HumanWare: Brailliant and Mantis Q40.

  — [Microsoft, Appendix C: Supported braille displays](https://support.microsoft.com/en-us/windows/appendix-c-supported-braille-displays-65c40265-8aa6-9b53-9bc8-8a7a87e5dd8a)
- Narrator braille works "with displays that use a USB or serial port. Bluetooth is not available for use with Narrator" (current Windows 10/11 page). Windows 11 22H2 added more displays. — [Microsoft, Chapter 8: Using Narrator with braille](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)

### Inferences
- Several displays popular in Italy work with no vendor driver: Help Tech Active Braille/Activator/Actilino, Eurobraille Esys/Esytime, Brailliant in OpenBraille mode, Orbit in HID mode. Freedom Scientific Focus and HIMS normally require vendor drivers; the HIMS WinUSB package is an alternative on Windows 11. A Python implementation of the Focus protocol would talk through the Freedom Scientific driver's interface, which NVDA's `freedomScientific.py` does via a custom USB protocol type in bdDetect. Read that driver before committing to support Focus.
- Bluetooth classic SPP shows up as a COM port, so pyserial or a ctypes CreateFile on COMx covers it. Bluetooth HID shows up as a HID device. No braille display I found requires a BLE-only GATT link on Windows.

### Gaps
- I did not fetch manufacturer protocol PDFs for Handy Tech, Baum, Eurobraille or Freedom Scientific. The NVDA and BRLTTY driver sources are the practical protocol references.
- I did not verify whether Help Tech's current Activator Pro or Active Braille 2 implement the HID standard.

## 3. BRLTTY / BrlAPI on Windows: delegation versus native drivers

### Takeaway
BRLTTY is LGPL-2.1-or-later, both the daemon and libbrlapi. It runs on Windows as a "BrlAPI" service and exposes BrlAPI over local named pipes. The Python `brlapi` binding (also LGPL-2.1+) gives write-dots and read-key access, and NVDA has used it for years. Narrator's braille is BRLTTY-based. Delegating to BRLTTY buys about 45 driver families for little code, but at a cost:
- users must install BRLTTY and switch the USB driver to libusb or WinUSB;
- there is no Bluetooth autodetect for most families, and BRLTTY on Windows has no native HID backend;
- BRLTTY intercepts braille keyboard input;
- the binding is harder to ship and is not part of NVDA's auto-detect.

### Cited Findings
- **License:**
  - BRLTTY README: "BRLTTY is free software, distributed under version 2.1 or later of the GNU Lesser General Public License"; the repository ships LICENSE-LGPL (LGPL 2.1). — [BRLTTY README.md](https://github.com/brltty/brltty/blob/master/README.md)
  - The same LGPL-2.1-or-later wording is in the libbrlapi source header (`Programs/brlapi_client.c`) and the Python binding header (`Bindings/Python/brlapi.pyx`). — [brlapi_client.c](https://github.com/brltty/brltty/blob/master/Programs/brlapi_client.c); [brlapi.pyx](https://github.com/brltty/brltty/blob/master/Bindings/Python/brlapi.pyx)
  - **Conflict:** the online HTML manual still says BRLTTY is "placed under the terms of version 2 or later of The GNU General Public License". — [BRLTTY Manual](https://brltty.app/doc/Manual-BRLTTY/English/BRLTTY.html)
  - NVDA's copying.txt lists "BrlAPI (LGPL-3)" among third-party components, which also differs from the source headers. — [NVDA copying.txt](https://github.com/nvaccess/nvda/blob/master/copying.txt)
  - Either way, the result is GPL-3-compatible (see section 4).
- **Windows packaging:**
  - The installer installs `brlapi-0.8.dll` into System32 and installs and starts a Windows service named `brlapi` (`net start brlapi`). — [BRLTTY Windows/brltty.nsi](https://github.com/brltty/brltty/blob/master/Windows/brltty.nsi)
  - `enable-brlapi.bat` and `disable-brlapi.bat` install and remove the BrlAPI service. — [BRLTTY Documents/README.Windows](https://github.com/brltty/brltty/blob/master/Documents/README.Windows)
- **USB on Windows:**
  - BRLTTY reaches USB devices through LibUSB-Win32 or LibUSB-1.0, with WinUSB packages also shipped. LibUSB-1.0 is preferred when both are present. — [README.Windows](https://github.com/brltty/brltty/blob/master/Documents/README.Windows)
  - The `Windows/` folder ships `libusb-1.0.inf`, `libusb.inf` and `winusb.inf`, which bind braille VID/PIDs to libusb or WinUSB. — [BRLTTY Windows/ directory](https://github.com/brltty/brltty/tree/master/Windows); [libusb-1.0.inf mirror](https://third-party-mirror.googlesource.com/brltty/+/refs/heads/master/Windows/libusb-1.0.inf)
  - BRLTTY's generic HID I/O layer has only `hid_linux.c` and `hid_none.c` backends. There is no `hid_windows.c`, but `usb_hid.c` and `usb_winusb.c` exist. — [BRLTTY Programs/ directory](https://github.com/brltty/brltty/tree/master/Programs)
  - BRLTTY 6.5 (2022) added Bluetooth HID support on Linux and a `brltty-hid` tool. — [BRLTTY mailing list, 2022-06](https://brltty.app/pipermail/brltty/2022-June/019420.html)
- **Sharing the device:**
  - BRLTTY's `release-device` defaults to "on" on Windows and "off" elsewhere. It releases the braille device when the current window cannot be read. — [brltty.conf.in](https://github.com/brltty/brltty/blob/master/Documents/brltty.conf.in)
  - README.Windows, "Sharing the Braille Device with Other Screen Readers": both BRLTTY and the other screen reader must be told to share. Release and regain "take a noticeable amount of time". With JAWS over USB, "the cable needs to be unplugged/replugged" in some cases. — [README.Windows](https://github.com/brltty/brltty/blob/master/Documents/README.Windows)
- **NVDA's BRLTTY driver** (`brltty.py`):
  - imports `brlapi`, opens `brlapi.Connection()`, calls `enterTtyModeWithPath()`, and writes with `writeDots()`;
  - polls `readKey` every 50 ms and maps BRLTTY command codes (`KEY_CMD_*`, for example fwinlt) to gestures;
  - calls `ignoreKeys` on symbol keys, so BRLTTY handles braille typing itself;
  - supports only local connections via named pipes `//./pipe/`, and `check()` requires an existing BrlAPI pipe;
  - drains pending keys before writing, to work around a BRLTTY freeze.

  — [NVDA source: brailleDisplayDrivers/brltty.py](https://github.com/nvaccess/nvda/blob/master/source/brailleDisplayDrivers/brltty.py)
- The NVDA guide says BRLTTY "is not involved in NVDA's automatic background braille display detection" and that it currently handles braille keyboard input itself. — [NVDA User Guide, BRLTTY](https://download.nvaccess.org/documentation/userGuide.html#BRLTTY)
- The Python binding exposes parameters such as `PARAM_DISPLAY_SIZE`, `PARAM_DRIVER_NAME`, `PARAM_DEVICE_MODEL`, `PARAM_BOUND_COMMAND_KEYCODES` and `PARAM_DEFINED_DRIVER_KEYCODES` (BrlAPI 0.8). — [brlapi.pyx](https://github.com/brltty/brltty/blob/master/Bindings/Python/brlapi.pyx)
- **Narrator:**
  - Narrator braille is a Windows optional feature, "Accessibility – Braille support", installed from Narrator settings.
  - A "Braille display driver" selector lets users switch to the driver their third-party screen reader uses. Users of JAWS 2022.2204.20 or later can skip that step. — [Microsoft, Chapter 8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
  - Community: "Narrator uses BRLTTY", and Microsoft ships libusb-style drivers while other screen readers want vendor drivers. — [AppleVis comment thread "libusb vs vendor Braille drivers on Windows"](https://applevis.com/comment/185957)

### Inferences
- The Narrator driver switch rebinds a device between the vendor driver and a libusb/WinUSB driver that BRLTTY can use. A device bound to WinUSB for Narrator is invisible to native drivers that expect the vendor's virtual COM port or vendor driver, and the reverse also holds. Grillo should detect and explain this state.
- Recommended architecture:
  - native drivers for HID-standard displays and for the three to five families most used in Italy (Help Tech, Eurobraille, Brailliant/HumanWare HID, Baum/Orbit, Focus);
  - an optional BrlAPI client as a fallback for everything else, as NVDA does;
  - not delegating everything to BRLTTY, because of the Windows HID gap, the Bluetooth limits, the USB driver rebinding and the dependence on an external install.
- The `brlapi` Python module needs a compiled extension against `brlapi-0.8.dll`. Bundling it into a frozen Python app is possible, since NVDA does it, but adds a native build step.

### Gaps
- I found no first-party Microsoft documentation stating that Narrator embeds BRLTTY. The claim rests on community sources and the matching driver list.
- I did not confirm whether BRLTTY's Windows build uses WinUSB for HID-class braille devices, or whether it has any auto-detection over Windows Bluetooth.
- I did not verify a PyPI wheel for `brlapi` on Windows. It is likely unavailable, so it would have to be built.

## 4. Licensing: can a GPL-3.0 project reuse NVDA and BRLTTY code?

### Takeaway
Yes, for both. NVDA is "GPL version 2 or later, with two special exceptions", so its brailleDisplayDrivers, hwIo and bdDetect code can be copied into a GPL-3.0 project and distributed under GPL-3.0. BRLTTY and libbrlapi are LGPL-2.1-or-later, which the FSF lists as compatible with GPLv3. Keep copyright headers and attribution, and do not import NVDA-specific exceptions into Grillo's license.

### Cited Findings
- NVDA copying.txt says:
  - "NVDA is available under the GNU General Public License version 2 or later, with two special exceptions."
  - Plugins and drivers must be GPLv2-or-later, but may use non-GPL components, such as a proprietary synthesizer.
  - Microsoft redistributable runtime DLLs are an exception.
  - Third-party components keep their own licenses: eSpeak GPL-3, LibLouis and BrlAPI listed as LGPL-3, Python PSF.
  - copying.txt overrides per-file headers.

  — [NVDA copying.txt](https://github.com/nvaccess/nvda/blob/master/copying.txt)
- Per-file headers agree:
  - hidBrailleStandard.py and hwIo/hid.py say "GPL version 2 or later, as modified by the NVDA license". — [hidBrailleStandard.py](https://github.com/nvaccess/nvda/blob/master/source/brailleDisplayDrivers/hidBrailleStandard.py); [hwIo/hid.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/hid.py)
  - bdDetect.py and brltty.py say only "covered by the GNU General Public License. See the file COPYING", so copying.txt's GPLv2+ applies. — [bdDetect.py](https://github.com/nvaccess/nvda/blob/master/source/bdDetect.py)
- FSF: "GPLv2 is, by itself, not compatible with GPLv3", but where software allows "later versions" you can use it under GPLv3. LGPLv2.1 "is compatible with GPLv2 and GPLv3". — [FSF license list](https://www.gnu.org/licenses/license-list.html)
- BRLTTY and libbrlapi: LGPL-2.1-or-later, per the README and source headers. — [BRLTTY README](https://github.com/brltty/brltty/blob/master/README.md)

### Inferences
- Copied NVDA files become part of a GPL-3.0 work. The "or later" option allows this. Keep the NV Access, Babbage and de Ruijter copyright lines and note the modifications.
- NVDA's two "special exceptions" only permit things; they do not restrict. Grillo does not need to carry them, but must not drop third-party notices.
- Porting is not a copy-paste job, because the NVDA driver code depends on NVDA internals: `braille.BrailleDisplayDriver`, `inputCore`, `bdDetect.DriverRegistrar`, `config`, `winBindings`, and `serial.win32` from pyserial. An adapter layer, or a reimplementation following the same logic, is needed.
- Using BRLTTY's C code or binaries, or the brlapi Python binding, inside a GPL-3.0 program is fine. If Grillo bundles BRLTTY binaries it must provide their source (LGPL obligations).

### Gaps
- I did not check whether every file in NVDA's brailleDisplayDrivers carries contributor-specific terms that differ from copying.txt. copying.txt says it takes precedence.
- The NVDA and BRLTTY statements of BrlAPI's LGPL version (3 versus 2.1+) differ. This is not material for GPL-3.0 compatibility.

## 5. Auto-detection (NVDA bdDetect and BRLTTY)

### Takeaway
NVDA scans in the background. Drivers register USB VID/PID tables, sorted by protocol type (HID, serial or custom), and Bluetooth name-match functions. Device-change messages trigger a rescan, vendor drivers win over the generic HID 0x41 match, and the scan stops at the first driver that connects. BRLTTY's "auto" tries a fixed list of driver codes per bus, uses a Bluetooth name-prefix table, and lets each driver probe. Grillo can copy NVDA's model.

### Cited Findings
- **How bdDetect is organised:**
  - `ProtocolType` is HID, SERIAL or CUSTOM; `CommunicationType` is USB or BLUETOOTH.
  - USB IDs must look like `VID_xxxx&PID_XXXX`, in uppercase hex.
  - Matching order: custom-protocol USB devices, then USB HID, then USB serial COM ports. Entries flagged as fallbacks are yielded last.
  - Bluetooth: serial COM ports with a Bluetooth name, and HID devices whose provider is Bluetooth, are passed to each driver's match function.

  — [NVDA source: bdDetect.py](https://github.com/nvaccess/nvda/blob/master/source/bdDetect.py)
- **HID 0x41 and scanning:**
  - The HID 0x41 match runs after vendor matching, so dedicated drivers take precedence.
  - Scans run on a single-thread ThreadPoolExecutor. `WM_DEVICECHANGE` with `DBT_DEVNODES_CHANGED` triggers a rescan, and a rescan cancels the queued scan.
  - Bluetooth results are cached and polled when the user switches app.
  - The preferred device is tried first, and each match goes to `braille.handler.setDisplayByName` until one succeeds.
  - Drivers register through `DriverRegistrar.addUsbDevice(s)`, `addBluetoothDevices(matchFunc)` and `addDeviceScanner`.
  - Caiku Albatross is moved last because its detection conflicts with others.

  — [bdDetect.py](https://github.com/nvaccess/nvda/blob/master/source/bdDetect.py)
- **BRLTTY auto-detection:**
  - Autodetectable drivers per bus: serial md, pm, ts, ht, bn, al, bm, pg, sk; USB al, bm, bn, cn, dp, eu, fs, hd, hm, ht, hw, ic, mt, pg, pm, sk, vo; Bluetooth fallback np, ht, al, bm.
  - For Bluetooth, BRLTTY first maps the device name to driver codes with `bthGetDriverCodes`.

  — [BRLTTY Programs/config.c](https://github.com/brltty/brltty/blob/master/Programs/config.c)
  - `bluetoothNameTable` maps name prefixes to drivers, for example "Actilino ALO", "Activator AC4", "Active Braille AB" and "Active Star AS" to ht, "ALVA BC" to al, and "APH Mantis" and "APH Chameleon" to hw. — [BRLTTY Programs/bluetooth_names.c](https://github.com/brltty/brltty/blob/master/Programs/bluetooth_names.c)
  - Device syntax: `serial:path`, `usb:[serial-number]`, `bluetooth:[address]`. `braille-driver auto` autodetects, and comma-separated lists are probed in turn. — [brltty.conf.in](https://github.com/brltty/brltty/blob/master/Documents/brltty.conf.in)
  - USB VID/PID tables are generated from per-driver definitions (`Programs/usb_devices.c`). — [BRLTTY Programs/](https://github.com/brltty/brltty/tree/master/Programs)

### Inferences
- Implementation recipe for Grillo:
  - enumerate with SetupAPI (`SetupDiGetClassDevs` for the HID interface GUID and for the COM-port class);
  - read the hardware IDs (`USB\VID_xxxx&PID_xxxx`) and the Bluetooth friendly name or bus-reported description;
  - match against per-driver tables, and for HID read `HIDP_CAPS.UsagePage == 0x41`;
  - listen for `WM_DEVICECHANGE`.
- NVDA's and BRLTTY's VID/PID and Bluetooth-name tables are facts as well as code. They can be reused under GPL-3 anyway.

### Gaps
- I did not extract the full VID/PID tables, which live in NVDA's per-driver `registerAutomaticDetection` and BRLTTY's `usb_devices.c`.

## 6. Exclusive access and coexistence with JAWS, NVDA and Narrator

### Takeaway
Only one process can usefully own a display. NVDA opens HID and serial exclusively by default. BRLTTY on Windows releases the device on unreadable windows by default, but handover is slow and sometimes needs a replug. Narrator has a driver selector to hand devices back to vendor drivers for JAWS and NVDA. Grillo must fail gracefully when the device is busy, and should release it when it stops or is suspended.

### Cited Findings
- NVDA `Hid(...)`: `exclusive=True` by default means share mode 0. — [hwIo/hid.py](https://github.com/nvaccess/nvda/blob/master/source/hwIo/hid.py)
- BRLTTY release-device behaviour and the JAWS USB replug issue. — [README.Windows](https://github.com/brltty/brltty/blob/master/Documents/README.Windows)
- Narrator's "Braille display driver" switching, and its note about JAWS 2022.2204.20 or later. — [Microsoft, Chapter 8](https://support.microsoft.com/windows/chapter-8-using-narrator-with-braille-3e5f065b-1c9d-6eb2-ec6d-1d07c9e94b20)
- Some ALVA and Brailliant devices also present a "HID keyboard simulation" interface that types into Windows directly; NVDA can toggle it with a gesture. — [NVDA User Guide](https://download.nvaccess.org/documentation/userGuide.html)

### Inferences
- When Grillo and NVDA or Narrator run side by side during testing, the display may be held by the other process. That gives false "not detected" results, so test with the other screen readers closed.

### Gaps
- There is no primary source on how Windows 11's new native HID braille in Narrator behaves when another screen reader holds the device.

## 7. Display key input: routing, panning, chords, space+dot

### Takeaway
Drivers report raw key identities, not commands. Grillo needs a gesture layer like NVDA's:
- routing keys as an indexed key family carrying the cell number;
- panning and rocker keys as named keys;
- Perkins input as a dots bitmask plus space, fired on release of the whole chord.

A per-driver gesture map turns these into commands. Space+dot chords become commands; dots alone become text through a liblouis back-translation layer.

### Cited Findings
- HID standard driver:
  - tracks pressed keys and fires one gesture when the chord is released;
  - dot usages set bits in `dots`, and Space/LeftSpace/RightSpace set `space`;
  - any non-braille key clears braille-input state;
  - Router Set 1 keys produce `routing` gestures with `routingIndex`, and two routers at once mean "select range";
  - pan left / rocker up scroll back, pan right / rocker down scroll forward, `up+down` toggles tether;
  - chords map to arrows, Tab, Escape, Enter and Alt+Tab.

  — [hidBrailleStandard.py](https://github.com/nvaccess/nvda/blob/master/source/brailleDisplayDrivers/hidBrailleStandard.py); [NVDA User Guide HID key table](https://download.nvaccess.org/documentation/userGuide.html#HIDBraille)
- Vendor example, Help Tech, with keys named per device:
  - left/up/b3 and right/down/b6 scroll;
  - b4/b5 move between lines;
  - `routing` and `multiRouting`;
  - b2+b4+b5 is alt, b4+b6 is escape;
  - holding a key repeats it.

  — [NVDA User Guide, Help Tech](https://download.nvaccess.org/documentation/userGuide.html)
- BrlAPI reports keys either as BRLTTY commands, such as fwinlt (full window left) or ROUTE with an argument, or as driver keycodes (`PARAM_DEFINED_DRIVER_KEYCODES`). NVDA uses the command form and leaves braille typing to BRLTTY. — [NVDA brltty.py](https://github.com/nvaccess/nvda/blob/master/source/brailleDisplayDrivers/brltty.py); [brlapi.pyx](https://github.com/brltty/brltty/blob/master/Bindings/Python/brlapi.pyx)
- BRLTTY key bindings per display are documented at brltty.app. — [BRLTTY KeyBindings](https://brltty.app/doc/KeyBindings/)

### Inferences
- Bindings should be user-remappable and stored per driver and model, with key names that match NVDA's conventions where possible. Italian users of both readers would then find familiar gesture names.

### Gaps
- I did not research JAWS's or Narrator's key-command conventions for space+dot chords, nor how 8-dot computer braille input maps for Italian tables.
