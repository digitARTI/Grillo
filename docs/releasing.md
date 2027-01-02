# Publishing a release (for maintainers)

How a version of Grillo goes out, what to do in an emergency, and what to do if a signing key is lost or stolen. Back
to the [README](../README.md). How updates work is in [updates.md](updates.md), the installer in
[installer.md](installer.md).

The workflows on GitHub are turned off: everything here runs on your own computers. You need a computer with git, `gh`
signed in to the repository and PyNaCl (`pip install pynacl`), and a Windows PC with Python 3.12 and Inno Setup 6.7.1.
They can be the same PC. For the [Mac files](#the-mac-files) you also need a Mac with an Apple chip, with Apple's
command line tools, Rosetta, `uv` and Babel, which builds them all, and an Intel Mac to try the Intel package. **Every release carries the Mac files**: the install command of
[macos.md](macos.md) downloads from the latest release, and fails on a release without them.

## Before starting

1. **Everything that goes out is in `main`.** If you have just merged a pull request, check that it is really merged:
   `gh pr view NUMBER --json state` must say `MERGED`. GitHub can refuse a merge for a moment after a push.
2. **The tests pass** on that commit, on macOS and on Windows ([CONTRIBUTING.md](../CONTRIBUTING.md#how-to-test)).
3. **The number is free:** `gh release list` shows the published versions and the drafts.
4. **Decide `BASE`** in `grillo/version.py`. An update replaces only `grillo\`. Raise `BASE` only if the new code does
   not work with the Python, the libraries, `nativo\` and `modelli.sha256` of the old package: then Grillo plus U
   offers the full installer instead of the code. Do not raise it for a file the code can do without. The next one is
   **6, never 5** (5 was only 0.2.6's). The script refuses to publish if `nativo/` or `modelli.sha256` changed since the
   last release and `BASE` did not, and warns you if the libraries or `avvio.py` changed. `avvio.py` is outside `grillo\`:
   installed Windows copies keep the old one until a full installer, so new `grillo\` code must keep working with the old
   `avvio.py`.
5. **Decide `MAC_BASE` and `APP_MAC`** in `grillo/version.py` (see [below](#when-mac_base-and-app_mac-go-up)).
6. **Write the new version in the two READMEs** (the note at the top) and in [CHANGELOG.md](../CHANGELOG.md) («Not
   released yet» becomes the version and its date), commit and push to `main`.

## The release

Replace `X.Y.Z` with the version. The key in use is in `~/.grillo-firma/uso.key`, outside the repository.

1. **Try it**, from a clean checkout of `main`. It builds and checks everything in `dist/release/` and changes nothing:

   ```
   python tools/publish_release.py X.Y.Z --key ~/.grillo-firma/uso.key --notes "One short sentence" --dry-run
   ```

   Keep `--notes` short: it goes into the signed manifest, and Grillo reads it aloud after the update. The long notes are
   written on the release page, at step 8.

2. **Create the draft:** the same command without `--dry-run`. It commits the version in `grillo/version.py`, pushes it
   to `main` and creates a draft release with the zip, the manifest and its signature. Nobody sees a draft, the
   updater included. It prints the commit: the next steps call it `SHA`.

3. **Build the installer on Windows**, from that exact commit, in a new folder with a new `.venv`:

   ```
   git clone https://github.com/digitARTI/Grillo.git Grillo-release
   cd Grillo-release
   git checkout SHA
   py -3.12 -m venv .venv
   .venv\Scripts\python -m pip install -r requirements-windows.lock
   .venv\Scripts\python tools\generate_third_party.py --check
   .venv\Scripts\python tools\create_package.py --commit SHA
   .venv\Scripts\python tools\create_installer.py X.Y.Z
   ```

   The result is `dist\installatore\Grillo-Setup-X.Y.Z.exe`. While it is not signed with a commercial certificate,
   rename it to `Grillo-Setup-X.Y.Z-unsigned.exe`.

4. **Try the installer** on Windows: install, check that Grillo starts and speaks, uninstall. Try it with a double click
   too, answering Yes to the Windows prompt: a silent install does not go that way.

5. **Sign the installer** on the computer with the key. Compare the SHA-256 of the file on the two computers first
   (`certutil -hashfile FILE SHA256` on Windows, `shasum -a 256 FILE` on macOS):

   ```
   python tools/sign_installer.py X.Y.Z --key ~/.grillo-firma/uso.key --installer Grillo-Setup-X.Y.Z-unsigned.exe
   ```

6. **Add the files to the draft:** the installer, a `Grillo-Setup-X.Y.Z-unsigned.exe.sha256` file with one line (the
   SHA-256, two spaces, the name of the file) and the two files made at step 5:

   ```
   gh release upload vX.Y.Z Grillo-Setup-X.Y.Z-unsigned.exe Grillo-Setup-X.Y.Z-unsigned.exe.sha256 dist/release/grillo-X.Y.Z-installer.json dist/release/grillo-X.Y.Z-installer.json.sig
   ```

7. **Build, sign, try and add the Mac files**: [the Mac files](#the-mac-files).

8. **Write the notes** in a file, in English and in Italian: who can update with Grillo plus U and who needs the
   installer, what changed for the user, what has not been tried, the SHA-256 of the installer. Always repeat the tag
   and the commit, or the draft can lose its tag:

   ```
   gh release edit vX.Y.Z --notes-file notes.md --tag vX.Y.Z --target SHA
   ```

9. **Check the draft** before publishing it, from the clean checkout of step 2 (with `gh` signed in):

   ```
   python tools/check_release_assets.py X.Y.Z
   ```

   It says which files are missing or unexpected, and checks that `install-grillo.sh` is, byte for byte, the one of the
   release's commit and does not carry the development key. Publish only if it ends without an error. The draft has these
   16 files:

   - `grillo-X.Y.Z.zip`
   - `grillo-X.Y.Z.json`
   - `grillo-X.Y.Z.json.sig`
   - `grillo-X.Y.Z-installer.json`
   - `grillo-X.Y.Z-installer.json.sig`
   - `Grillo-Setup-X.Y.Z-unsigned.exe`
   - `Grillo-Setup-X.Y.Z-unsigned.exe.sha256`
   - `Grillo-mac-arm64-X.Y.Z.tar.gz`
   - `Grillo-mac-arm64-X.Y.Z.tar.gz.sig`
   - `grillo-X.Y.Z-mac-arm64.json`
   - `grillo-X.Y.Z-mac-arm64.json.sig`
   - `Grillo-mac-x86_64-X.Y.Z.tar.gz`
   - `Grillo-mac-x86_64-X.Y.Z.tar.gz.sig`
   - `grillo-X.Y.Z-mac-x86_64.json`
   - `grillo-X.Y.Z-mac-x86_64.json.sig`
   - `install-grillo.sh`

   Its commit is the one of step 2.

10. **Publish:**

   ```
   gh release edit vX.Y.Z --draft=false --latest --tag vX.Y.Z --target SHA
   ```

   From now on Grillo offers it to everyone, within a day.

11. **Check from outside:** download the installer from the release page and compare its SHA-256, and press Grillo plus U
    in an older version. On a Mac run the install command of [macos.md](macos.md).

If the script stops after the commit because the push was refused, it says how to undo the commit. If the draft is wrong,
correct it or delete it (`gh release delete vX.Y.Z`) before publishing: nobody has seen it. The version is already
written in `main`, so after deleting a draft start again with the next number.

## The Mac files

`tools/publish_release.py` puts `base_mac` in the manifest of the code and checks `MAC_BASE`, but it does not build or
upload the Mac files: this is by hand, and `tools/check_release_assets.py` (step 9) says if one is missing. Use a clean checkout of the commit `SHA` of step 2, on the
Apple chip Mac, with a virtual environment that has `babel` and `pynacl` (`python3.12 -m venv .venv`, then
`.venv/bin/pip install babel pynacl`). The tools refuse to build from uncommitted files.

`CERT` below is the SHA-1 of our certificate, the one written in `install-grillo.sh` as `GRILLO_CERT`.

1. **Build Grillo.app**, once, on the Apple chip Mac. It is for both chips:

   ```
   .venv/bin/python tools/create_mac_app.py --output dist/mac-app --sign-identity CERT --keychain ~/.grillo-firma/mac/grillo-mac.keychain-db
   ```

2. **Build the arm64 package** on the Apple chip Mac:

   ```
   uv python install 3.12
   .venv/bin/python tools/create_mac_package.py X.Y.Z --arch arm64 --python "$(dirname "$(dirname "$(uv python find --managed-python --system 3.12)")")" --app dist/mac-app/Grillo.app --output dist/mac --sign-identity CERT --keychain ~/.grillo-firma/mac/grillo-mac.keychain-db
   ```

3. **Build the x86_64 package** on the same Mac, with `uv`'s x86_64 Python, which runs under Rosetta
   (`softwareupdate --install-rosetta` if the Mac does not have it yet):

   ```
   uv python install cpython-3.12.13-macos-x86_64-none
   .venv/bin/python tools/create_mac_package.py X.Y.Z --arch x86_64 --python ~/.local/share/uv/python/cpython-3.12.13-macos-x86_64-none --app dist/mac-app/Grillo.app --output dist/mac --sign-identity CERT --keychain ~/.grillo-firma/mac/grillo-mac.keychain-db
   ```

   So the private key never leaves the release machine. It takes about five minutes and gives a package of about 360 MB
   (arm64: three minutes, 320 MB). The Intel Mac is only used to **try** the package (step 5).

4. **Sign both packages**, on the computer with the two keys (a Mac: the tool checks the signatures with `codesign`).
   Once with `arm64` and once with `x86_64`:

   ```
   .venv/bin/python tools/sign_mac_package.py X.Y.Z --arch arm64 --package dist/mac/Grillo-mac-arm64-X.Y.Z.tar.gz --mac-key ~/.grillo-firma/mac/grillo-mac.pem --key ~/.grillo-firma/uso.key --certificate ~/.grillo-firma/mac/grillo-mac.cer.pem
   ```

   It writes the `.sig` beside the package and the manifest with its `.sig` in `dist/release/`. Never release what
   `--trial` makes: its files have `TRIAL-DO-NOT-RELEASE` in their names.

5. **Try both**, each on its Mac: clean install, first start with the permissions, the reader and the assistant, Grillo
   plus U, uninstall. To install from your own folder instead of GitHub, make a folder with a file `latest` that holds
   the text `vX.Y.Z` and the folder `download/vX.Y.Z/` with the package and its `.sig`, then:

   ```
   GRILLO_INSTALL_URL=file:///full/path/of/that/folder bash install-grillo.sh
   ```

   This is a real install on that Mac.

6. **Add the nine files to the draft.** `install-grillo.sh` is uploaded as it is in the repository at `SHA`, from the clean
   checkout, not edited:

   ```
   gh release upload vX.Y.Z install-grillo.sh dist/mac/Grillo-mac-arm64-X.Y.Z.tar.gz dist/mac/Grillo-mac-arm64-X.Y.Z.tar.gz.sig dist/release/grillo-X.Y.Z-mac-arm64.json dist/release/grillo-X.Y.Z-mac-arm64.json.sig dist/mac/Grillo-mac-x86_64-X.Y.Z.tar.gz dist/mac/Grillo-mac-x86_64-X.Y.Z.tar.gz.sig dist/release/grillo-X.Y.Z-mac-x86_64.json dist/release/grillo-X.Y.Z-mac-x86_64.json.sig
   ```

### When `MAC_BASE` and `APP_MAC` go up

A code update replaces only `grillo/`. Python, the libraries, `avvio.py`, `mac-app.json`, `nativo/liblouis/` and
`Grillo.app` reach an installed Mac only with the whole package, and a Mac asks for the whole package only when
`MAC_BASE` is higher than its own.

- **`MAC_BASE`** goes up whenever the new code does not work with what an installed Mac has outside `grillo/`: the
  libraries of `requirements-mac.lock`, Python, `avvio.py`, liblouis, `Grillo.app`. Raise it also when installed Macs
  must get something else the package brings: a change of `install-grillo.sh` they need, or the license texts.
- **`APP_MAC`** goes up when `Grillo.app` changes: `mac/launcher.c`, `mac/Info.plist.in`, the permission texts or the
  icon. The install script replaces the app only when it is missing, not signed with our certificate, or older. A new
  `APP_MAC` reaches the Macs already installed only with a higher `MAC_BASE`.

`publish_release.py` refuses to publish, compared with the last release tag:

- if `requirements-mac.lock`, `avvio.py`, any file of `mac/`, `APP_MAC` or the liblouis of the package changed and
  `MAC_BASE` did not go up. Of `nativo/liblouis/` that is `liblouis.dylib`, `build_mac.sh`, `COPYING.LESSER` and
  `tables/`. The first two are not in the Windows package, so they never ask for a higher `BASE`; every other file of
  `nativo/` still does;
- if `mac/launcher.c`, `mac/Info.plist.in`, `mac/Grillo.icns` or a `mac/*.lproj` file changed and `APP_MAC` did not go
  up.

While the last release has no Mac app (no `mac/launcher.c` in its tag), only the rule for `requirements-mac.lock` counts.
It does not check the rest: Python, `tools/create_mac_app.py` (which also shapes the app),
`install-grillo.sh` and the licenses are yours to decide.

## An urgent fix

The way is the same: the script publishes what is in `main`, so the fix goes there first. If `main` has work that is not
ready, revert that work, publish, and put it back afterwards. Do not skip the tests, the dry run and the installer:
whoever installs for the first time gets the installer, not the update.

Security problems arrive as described in [SECURITY.md](../SECURITY.md). Say what the problem was in the notes only when
the fixed version is out.

## Withdrawing a release

Grillo never goes back to an older version by itself from the releases page: withdrawing a release stops those who have
not updated yet, and does nothing for the others.

1. **Stop it:** `gh release edit vX.Y.Z --draft --tag vX.Y.Z --target SHA`. The release before it must become the latest
   again: check with `gh release view --json tagName`.
2. **Publish a higher version** with the fix, or with the old code. It is the only way to reach those who already
   updated. Never publish other files under a number already used.
3. **Tell people** in the notes of the new version how to go back: «Go back to the previous version» in the Grillo menu.

A version that does not start goes back by itself ([updates.md](updates.md#how-it-works)).

## The signing keys

`python tools/generate_key.py FOLDER` creates two keys, outside the repository: `uso.key` (in use) and `riserva.key`
(spare), and prints the two public keys for `KEYS` in `grillo/aggiorna.py`. Every installed Grillo accepts a release signed
by either key of its own `KEYS`.

Keep the two secret keys in **two different places**, each with a backup copy: the spare is useless if whoever takes the
first key takes the spare too, or if one broken disk loses both. Never put them in the repository, in a release, in a CI
or in a message.

**The key in use is lost.** Nothing is at risk and updates go on with the spare:

1. run `generate_key.py` in a new folder. Keep its `riserva.key` as the new spare and delete its `uso.key`;
2. in `KEYS` put the old spare first and the new spare second, and remove the lost key;
3. publish a release as above, with the old spare as `--key` in both scripts. From now on it is the key in use.

**The key in use is stolen,** or may have been. Do the same three steps at once, as an urgent fix. The version that
arrives no longer accepts the stolen key. Until they update, the old versions still accept it, and nothing can revoke it
from afar. The thief also needs to publish on this repository, because Grillo downloads only from there: so check the
GitHub account too (password, two-factor authentication, sessions, access tokens, the files of the latest releases).
Say in the notes that everyone should update.

**The spare is lost or stolen.** Make a new spare, put it in `KEYS` in place of the old one, and publish a release signed
with the key in use.

**Both are lost or stolen.** No update can reach the installed versions safely. Make two new keys, publish a full
installer with the new `KEYS`, and ask everyone, wherever Grillo is announced, to download it by hand.

### The Mac certificate

`tools/generate_mac_certificate.py` made it once. It is in `~/.grillo-firma/mac/`, never in the repository:
`grillo-mac.pem` (the private key, not encrypted), `grillo-mac.cer.pem` (the certificate), `grillo-mac.pub.pem` (the
public key) and `grillo-mac.keychain-db` (both, for `codesign`). It signs `Grillo.app`, the Python inside the package and,
with `sign_mac_package.py`, the packages that the install command checks. Its SHA-1 is in
[compat-contracts.md](compat-contracts.md#17-grillo-installed-as-a-mac-app). It expires in December 2046.

**Keep a copy of the whole folder in another place.** If it is lost, or stolen:

1. make a new one with `generate_mac_certificate.py`;
2. put its public key and its SHA-1 in `install-grillo.sh` (`GRILLO_KEY`, `GRILLO_CERT`);
3. raise `APP_MAC` and `MAC_BASE`, and publish a release with the new app and packages.

What it costs: everyone has to give Grillo the four permissions again, macOS may ask for the saved keys again, and old
copies of the install script refuse the new packages. If it is stolen, check the GitHub account too, as above.
