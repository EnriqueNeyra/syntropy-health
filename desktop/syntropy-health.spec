# PyInstaller build for the Mac and Windows apps:  pyinstaller desktop/syntropy-health.spec
# Mac: dist/Syntropy Health.app. Windows: dist/Syntropy Health/ with "Syntropy Health.exe" (the app) and
# "syntropy-health.exe" (the same program with a console, for the command line and AI apps' stdio MCP).
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

ROOT = Path(SPECPATH).parent
sys.path.insert(0, str(ROOT))
from app.core.config import APP_VERSION  # noqa: E402
DESKTOP = ROOT / "desktop"

datas = [
    (str(ROOT / "LICENSE"), "."),
    (str(ROOT / "NOTICE"), "."),
    (str(ROOT / "app" / "static"), "app/static"),
    (str(ROOT / "app" / "core" / "migrations"), "app/core/migrations"),
    (str(ROOT / "app" / "data"), "app/data"),
    (str(DESKTOP / "icons"), "icons"),
]
hidden = [*collect_submodules("app"), *collect_submodules("uvicorn"), *collect_submodules("zeroconf"), "ifaddr", "sqlcipher3.dbapi2", "sqlcipher3._sqlite3", "tray", "updater", "sites", "own_pages", "recovery", "joined_server"]
if sys.platform == "win32":
    hidden += ["pystray._win32", "webview.platforms.edgechromium", "webview.platforms.winforms", "windows_window"]
elif sys.platform == "darwin":
    # Vision reads photos and scans of lab reports; Quartz reads HEIC. Both are imported only when needed, so the packager can't see them.
    # Security reads the certificate a joined server's door shows the window (mac_trust.py).
    hidden += ["webview.platforms.cocoa", "mac_window", "mac_sign_in", "mac_trust", *collect_submodules("Security"),
               *collect_submodules("Vision"), *collect_submodules("CoreML"), *collect_submodules("Quartz")]

a = Analysis([str(DESKTOP / "syntropy_desktop.py")], pathex=[str(ROOT), str(DESKTOP)], datas=datas,
             hiddenimports=hidden, excludes=["tkinter", "pytest", "IPython", *(["pi_heif", "pillow_heif"] if sys.platform == "darwin" else [])], noarchive=False)
pyz = PYZ(a.pure)

version = None
if sys.platform == "win32":
    # What Windows calls the app in its own messages (notifications, the firewall's question, Task Manager), and the file's
    # Properties. Without it they show the file's name.
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
                                                     VarStruct, VSVersionInfo)
    numbers = tuple(int(n) for n in (*APP_VERSION.split("."), "0", "0")[:4])
    version = VSVersionInfo(ffi=FixedFileInfo(filevers=numbers, prodvers=numbers), kids=[
        StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", "Syntropy Health"), StringStruct("ProductName", "Syntropy Health"),
            StringStruct("CompanyName", "Syntropy Labs"), StringStruct("LegalCopyright", "© 2026 Syntropy Labs"),
            StringStruct("FileVersion", APP_VERSION), StringStruct("ProductVersion", APP_VERSION)])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])

app_exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="Syntropy Health", console=False,
              version=version, icon=str(DESKTOP / "icons" / ("icon.ico" if sys.platform == "win32" else "icon.icns")),
              codesign_identity=None, entitlements_file=None)
programs = [app_exe]
if sys.platform == "win32":
    programs.append(EXE(pyz, a.scripts, [], exclude_binaries=True, name="syntropy-health", console=True,
                        version=version, icon=str(DESKTOP / "icons" / "icon.ico")))

coll = COLLECT(*programs, a.binaries, a.datas, name="Syntropy Health")

if sys.platform == "darwin":
    BUNDLE(coll, name="Syntropy Health.app", icon=str(DESKTOP / "icons" / "icon.icns"),
           bundle_identifier="io.syntropyhealth.desktop", version=APP_VERSION,
           info_plist={
               "CFBundleName": "Syntropy Health", "CFBundleDisplayName": "Syntropy Health",
               "CFBundleShortVersionString": APP_VERSION, "CFBundleVersion": APP_VERSION,
               "LSMinimumSystemVersion": "12.0", "NSHighResolutionCapable": True,
               "LSApplicationCategoryType": "public.app-category.healthcare-fitness",
               "NSHumanReadableCopyright": "© 2026 Syntropy Labs",
               # The window loads the app from its own server on this computer, or a joined household server's network
               # door: HTTPS with a key nothing vouches for, which the window holds to the key it paired with
               # (mac_trust.py). macOS lets an app judge a server's certificate itself on the local network, and for
               # Tailscale names with this exception.
               "NSAppTransportSecurity": {"NSAllowsLocalNetworking": True, "NSExceptionDomains": {
                   "ts.net": {"NSIncludesSubdomains": True, "NSExceptionAllowsInsecureHTTPLoads": True}}},
               "NSLocalNetworkUsageDescription": "Syntropy Health lets your phone and other devices on your network "
                                                 "reach it when you turn that on, and finds your household's server.",
               # The network door: announced as syntropyhealth.local when other devices may connect, and looked for
               # when joining a household's server.
               "NSBonjourServices": ["_https._tcp"],
           })
