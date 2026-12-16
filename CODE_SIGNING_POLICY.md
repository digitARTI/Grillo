# Code signing policy

Grillo is free software (GPL-3.0-or-later). Back to the [README](README.md).

**Current status: the installers are NOT signed yet.** The request to the SignPath Foundation was not accepted (the
project is new and still has little public reputation); we will try again when there is a history of releases and
users. Releases have an installer named `Grillo-Setup-X.Y.Z-unsigned.exe`, with its SHA-256 in the notes (installers
of 0.1.x had `-non-firmato` at the end of the name instead). This policy describes how signing will work when it is
in place. The build and signing flow is already ready in
[.github/workflows/rilascio.yml](.github/workflows/rilascio.yml) and turns on by itself with the secret
`SIGNPATH_API_TOKEN`.

When signing is active, the required line will appear here: «Free code signing provided by SignPath.io, certificate
by SignPath Foundation».

## What is signed

- Only the installers `Grillo-Setup-X.Y.Z.exe` of the releases published on
  <https://github.com/digitARTI/Grillo/releases>.
- Only what the GitHub Actions build of this repository produces from the public source code is signed, with the
  steps written in [.github/workflows/rilascio.yml](.github/workflows/rilascio.yml). A file built elsewhere is not
  signed.
- The uninstaller created inside the installer and the third-party programs the installer contains (Python, Qt,
  libraries) are not signed by us: they keep the signatures and licenses of their authors, listed in
  [THIRD_PARTY.md](THIRD_PARTY.md).

## Who decides

- **Author and approver of signatures:** digitARTI (GitHub account `digitARTI`), owner of the project. Approves every
  signing request for a release.
- **Code contributors:** changes arrive as pull requests that the author reviews. No external contribution goes into a
  release without that review.
- Whoever signs and approves uses two-factor authentication on GitHub and on SignPath.

## Code-only updates

Grillo's updater normally downloads only the code, in a zip that contains no executable programs. When a new version
needs the full installer, Grillo asks first and then downloads the installer, which is an executable program; another key
press opens it. In both cases Grillo checks an Ed25519 signature that is different from this one (the key stays on the
owner's computer), the size and the SHA-256. It is described in [docs/updates.md](docs/updates.md). It must not be
confused with the Windows signature.

## The local certificate

This is not a signature of ours on the release. When Grillo is installed for all the users, the installer creates on that
PC a certificate valid only there, adds it to the trusted root certificates of the PC, signs with it
`python\grillo_lettore.exe` (the launcher that lets Grillo read the apps started as administrator) and deletes the private
key. The uninstaller removes the certificate. The per-user install does not add it. The steps, and how to see it or remove
it, are in [docs/installer.md](docs/installer.md#the-all-users-install).

## Privacy

Grillo and its installer do not send personal data to anyone. The only network request the user did not ask for is the
daily check for updates to `api.github.com`, anonymous and possible to turn off in the settings. The assistant sends
the user's requests to the service the user chooses and configures. The keys of that service stay in the Windows
Credential Manager. Details in the [README](README.md#privacy), Privacy section.

## How to report a problem

For a signed file that looks tampered with, or for a revocation request, follow [SECURITY.md](SECURITY.md).
