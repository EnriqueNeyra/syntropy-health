# Syntropy Health for Mac and Windows

The app runs the Syntropy Health server on this computer and shows it in a native window: WebKit on a Mac, Edge
WebView2 on Windows. Closing the window leaves the server running behind a menu bar icon (Mac) or tray icon (Windows),
so the iPhone app keeps syncing and automations keep running. The icon's menu has:

- **Let Your iPhone and Other Devices Connect** — listen on the home network and Tailscale, not just this computer, and
  announce `syntropyhealth.local`. A password is always set (the app asks for one at setup), so other devices sign in with
  it. Setup, Settings → Security and the pairing dialog have the same switch. Pairing then gives the
  phone this computer's home address, and suggests the Tailscale name as its away-from-home address.
- **Open at Login** — start in the background when you log in (a LaunchAgent on a Mac, the Run key on Windows).
- **Back to Syntropy Health** — while the window is on another site, such as a health system's sign-in.
- **Check for Updates…** — also in the Mac app menu. See [Updates](#updates).
- **Quit** — stops the server. Cmd-Q and Quit in the Dock also quit; the window's close button only hides it.

Data lives in `~/Library/Application Support/Syntropy Health` or `%LOCALAPPDATA%\Syntropy Health`. The window opens
`http://localhost:8000`: the app keeps port 8000 (saved in `desktop.json`), or takes the next free one the first time
if something else already has it. If another program holds the saved port later, the app uses another one until its next
start, without saving it, because the saved one is what the phone was paired with. The menu and Alerts say so.

The window opens straight away with a starting page, since the first start after an update copies and upgrades the
database, which can take minutes. If the data can't be used it says why, with buttons to try again, restore a backup, set
a damaged file aside and start fresh (nothing is deleted: see [recovery.py](recovery.py)), or show the data folder.

Web pages in the window follow one set of rules on both systems ([sites.py](sites.py)): anything but the app's own
pages shows its site's name and a way back, can't talk to the app, and can't start another program. A link only leaves
the window as http, https or mailto, in the default browser or mail app, and only when a person clicked it.

Uninstalling asks whether to delete that data too, and keeps it unless you say so: on a Mac, **Syntropy Health →
Uninstall Syntropy Health…** quits, removes the login item, moves the app to the Trash and, if chosen, deletes the data
folder and what the window kept (cookies, cache, window position); on Windows the uninstaller asks, and also stops
anything still running from the app's folder and removes a `service install` made from it. Silent uninstalls keep the
data. See [Uninstall](https://health.syntropylabs.io/server/#uninstall).

Started with a command, the app acts as the `syntropy-health` command instead, without a window:
`"Syntropy Health.app/Contents/MacOS/Syntropy Health" mcp` (AI apps' stdio MCP), `… backup /a/folder/on/another/drive`, `… restore FILE`, `… info`. On
Windows, `syntropy-health.exe` next to the app is the console version of the same program.

## Updates

The server checks for new releases daily (app/services/updates.py); Settings → General → Updates shows the result, with
**Install and restart** and **Install updates automatically**. [updater.py](updater.py) does the installing:

1. Downloads the release's `Syntropy-Health-mac-arm64.dmg` or `Syntropy-Health-windows-setup.exe` and `SHA256SUMS`
   from GitHub (nowhere else, redirects included), and checks one against the other. `SHA256SUMS` has to be signed with
   the release key, in `SHA256SUMS.sig`. When the running app is signed, the new one must be signed by
   the same developer (Apple Team ID with the app's identifier, or Authenticode certificate). A check that can't be made
   counts as failed.
2. Automatic updates wait until the window is closed. Turning them off cancels the wait, and **Install and restart** ends it.
   One the owner asked for installs straight away.
3. A script takes over once the app has quit. Mac: it moves this app aside and puts the new one in its place. The app
   has to be somewhere it can write, like Applications. Windows: it copies the program folder into `updates\previous`
   and runs the setup program silently, keeping the install folder and choices. Either way it opens the new version (in
   the background if it was).
4. The script waits for the new version to say its server started, then throws the copy away. If the new version closes,
   can't upgrade the data, or takes more than 25 minutes, the script puts the copy back and opens it. That version restores
   the database from the copy made before upgrading it, says what happened in Settings and Alerts, and doesn't try the
   same release again automatically for a day. **Install and restart** tries it whenever the owner likes.

The release key's public half is `RELEASE_PUBLIC_KEY` in [updates.py](../app/services/updates.py). The private half is in GitHub's
`release` environment, which only runs for a `v*` tag can use, and in the owner's password manager. The apps and `syntropy-health
update` can't install a release without its signature, and the release workflow fails rather than publish one. It protects against
someone who can change a release's files, not against someone with the owner's whole GitHub account, who could have the workflow sign.
The key can't be replaced: apps out there trust only this one. A fork that publishes its own releases empties `RELEASE_PUBLIC_KEY`,
or puts its own key's public half there, and changes the tests that hold it.

A Mac or Windows PC that opens another computer's server (one it joined by pairing with it) checks from **Check for
Updates…** only.

## Signing

Unsigned apps work, but people have to get past a warning, and an update can't be checked against a signature.

**Mac.** Join the [Apple Developer Program](https://developer.apple.com/programs/) (yearly fee), create a **Developer ID
Application** certificate (Xcode → Settings → Accounts → Manage Certificates, or the developer website), export it from
Keychain Access as a `.p12`, and add these repository secrets; the release workflow then signs with the hardened runtime
and notarizes:

| Secret | Value |
|---|---|
| `MACOS_CERT_P12` | the `.p12`, base64 encoded (`base64 -i cert.p12 \| pbcopy`) |
| `MACOS_CERT_PASSWORD` | the password chosen when exporting it |
| `MACOS_SIGN_ID` | the certificate's name, `Developer ID Application: Your Name (TEAMID)` |
| `APPLE_ID`, `APPLE_TEAM_ID` | the Apple Account and Team ID the membership belongs to |
| `APPLE_APP_PASSWORD` | an app-specific password for that Apple Account (account.apple.com → Sign-In and Security) |

To renew it, which Apple asks for every year or so: make a new one on the developer website (Certificates → + → Developer ID Application, with
**G2 Sub-CA** as its intermediary: the other one stops on 1 February 2027), open it so that it's in Keychain Access, export it from
"My Certificates" as a `.p12`, and run `python3 scripts/new_mac_certificate.py FILE.p12`. That looks at whether it's the right one and
saves it for the release workflow. Don't revoke the old one: apps signed with a revoked certificate stop opening, while those signed
with one that has run out go on. Then put the new date in `RUNS_OUT` in `scripts/upkeep.py`.

**Windows.** Sign the setup program and the app with a code-signing certificate from a certificate authority, or with
Microsoft's Azure signing service. Either way the key lives in a hardware token or cloud service, so the workflow signs
through that service's tool. SmartScreen's warning fades as signed downloads build a reputation.

## Building

```bash
python3.12 -m venv .venv-desktop && .venv-desktop/bin/pip install -e ".[desktop]"
PYTHON=.venv-desktop/bin/python desktop/build-mac.sh        # desktop/dist/Syntropy-Health-<version>-mac-arm64.dmg
```

Icons are rendered from `app/static/img/icon.svg` by [icons/make-icons.sh](icons/make-icons.sh). The Mac icon follows
Apple's grid (an 824-pixel tile on a 1024 canvas), so it sits at the same size as other apps in the Dock.

`build-mac.sh` signs ad hoc by default, which runs on the Mac that built it. To share the app, sign it with a
"Developer ID Application" certificate and notarize it: set `SIGN_ID` and `NOTARY_PROFILE` (see the script, and
[Signing](#signing)).

Windows builds run on GitHub Actions ([.github/workflows/apps.yml](../.github/workflows/apps.yml)): PyInstaller,
then Inno Setup ([installer.iss](installer.iss)) makes a per-user installer that needs no administrator rights. CI
builds both apps on every push to main, and the Windows one on every pull request, opens them, and on Windows installs,
updates and uninstalls, so each CI run has them as artifacts. A tag like `v1.0.0` (matching `APP_VERSION`) runs [desktop.yml](../.github/workflows/desktop.yml), which builds
them signed, fails if the Mac app isn't signed and notarized, and publishes a GitHub release with both apps, the Python
wheel and `SHA256SUMS`: the version everyone's updates install. Without a code-signing
certificate, Windows SmartScreen warns on first launch ("More info → Run anyway").

Running from source, for development: `SYNTROPY_DATA_DIR=/tmp/syntropy-dev .venv-desktop/bin/python desktop/syntropy_desktop.py`
(set the data folder, or a clone would use the repository's `./data`).
