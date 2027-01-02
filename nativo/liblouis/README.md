# liblouis

The library that translates text into braille (grillo/braille_translate.py). It is by third parties, under the
LGPL-2.1-or-later license (text in `COPYING.LESSER`).

- `liblouis.dll`: from the official release 3.40.0, file `liblouis-3.40.0-win64.zip`
  (https://github.com/liblouis/liblouis/releases/tag/v3.40.0), folder `bin`, without changes.
  SHA-256 of the file here: `ae19af5aa5e07fb22a2085f9fd5128aaf2a3ea324de50edb63791816d2e94845`.
  The source code is at https://github.com/liblouis/liblouis (tag `v3.40.0`).
  Compared on 2026-12-17 with the official zip (SHA-256
  `3a72c502598f3eff4692a26421754491818b280f6b8f858ef148baaa1d076bb6`, the one GitHub shows): the DLL and all
  the tables below are identical.
- `liblouis.dylib`: the same version for macOS 11 and later, Apple silicon and Intel in one file. liblouis publishes no
  Mac build, so it was built on 2027-01-02 with `build_mac.sh` from the official source, without changes:
  `liblouis-3.40.0.tar.gz` of the same release, SHA-256
  `0527738de38be935dca6e9e0031d4700a07cb4ccf6e078939f330268bd482231` (the one Homebrew lists too).
  SHA-256 of the file here: `d1e23e7ffb97eec7db208be4f894396e51e3116f4e50be19fcc309e36aa6294a`. Two builds do not give the same bytes.
- `tables/`: from the same zip (`share/liblouis/tables`), without changes, only the Italian tables
  `it-it-comp6.utb` and `it-it-comp8.utb` with the files they include; the English tables `en-ueb-g1.ctb` and
  `en-us-comp8.ctb`, with the files they include, from the `tables` folder of the tag `v3.40.0` on GitHub, without
  changes.

The library is a separate, replaceable file: whoever wants to can put another compatible version in its
place. It comes with the installer, not with the code-only updates. Without it, Grillo uses the
8-dot fallback table (grillo/braille_table.py, generated with tools/generate_braille_table.py).
