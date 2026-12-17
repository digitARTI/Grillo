# Publishing a release (for maintainers)

How a version of Grillo goes out, what to do in an emergency, and what to do if a signing key is lost or stolen. Back
to the [README](../README.md). How updates work is in [updates.md](updates.md), the installer in
[installer.md](installer.md).

The workflows on GitHub are turned off: everything here runs on your own computers. You need a computer with git, `gh`
signed in to the repository and PyNaCl (`pip install pynacl`), and a Windows PC with Python 3.12 and Inno Setup 6.7.1.
They can be the same PC.

## Before starting

1. **Everything that goes out is in `main`.** If you have just merged a pull request, check that it is really merged:
   `gh pr view NUMBER --json state` must say `MERGED`. GitHub can refuse a merge for a moment after a push.
2. **The tests pass** on that commit, on macOS and on Windows ([CONTRIBUTING.md](../CONTRIBUTING.md#how-to-test)).
3. **The number is free:** `gh release list` shows the published versions and the drafts.
4. **Decide `BASE`** in `grillo/version.py`. An update replaces only `grillo\`. Raise `BASE` only if the new code does
   not work with the Python, the libraries, `nativo\` and `modelli.sha256` of the old package: then Grillo plus U
   offers the full installer instead of the code. Do not raise it for a file the code can do without. The next one is
   **6, never 5** (5 was only 0.2.6's). The script refuses to publish if `nativo/` or `modelli.sha256` changed since the
   last release and `BASE` did not, and warns you if the libraries changed.
5. **Write the new version in the two READMEs** (the note at the top) and in [CHANGELOG.md](../CHANGELOG.md) («Not
   released yet» becomes the version and its date), commit and push to `main`.

## The release

Replace `X.Y.Z` with the version. The key in use is in `~/.grillo-firma/uso.key`, outside the repository.

1. **Try it**, from a clean checkout of `main`. It builds and checks everything in `dist/release/` and changes nothing:

   ```
   python tools/publish_release.py X.Y.Z --key ~/.grillo-firma/uso.key --notes "One short sentence" --dry-run
   ```

   Keep `--notes` short: it goes into the signed manifest, and Grillo reads it aloud after the update. The long notes are
   written on the release page, at step 7.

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

7. **Write the notes** in a file, in English and in Italian: who can update with Grillo plus U and who needs the
   installer, what changed for the user, what has not been tried, the SHA-256 of the installer. Always repeat the tag
   and the commit, or the draft can lose its tag:

   ```
   gh release edit vX.Y.Z --notes-file notes.md --tag vX.Y.Z --target SHA
   ```

8. **Check the draft.** It has seven files: `grillo-X.Y.Z.zip`, `.json` and `.json.sig`, `grillo-X.Y.Z-installer.json`
   and `.json.sig`, the installer and its `.sha256`. Its commit is the one of step 2.

9. **Publish:**

   ```
   gh release edit vX.Y.Z --draft=false --latest --tag vX.Y.Z --target SHA
   ```

   From now on Grillo offers it to everyone, within a day.

10. **Check from outside:** download the installer from the release page and compare its SHA-256, and press Grillo plus U
    in an older version.

If the script stops after the commit because the push was refused, it says how to undo the commit. If the draft is wrong,
correct it or delete it (`gh release delete vX.Y.Z`) before publishing: nobody has seen it. The version is already
written in `main`, so after deleting a draft start again with the next number.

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
