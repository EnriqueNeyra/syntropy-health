# PyInstaller build for the Mac and Windows apps:  pyinstaller desktop/syntropy-health.spec
# Mac: dist/Syntropy Health.app. Windows: dist/Syntropy Health/ with "Syntropy Health.exe" (the app) and
# "syntropy-health.exe" (the same program with a console, for the command line and AI apps' stdio MCP).
import os
import re
import sys
from importlib.metadata import distribution
from pathlib import Path

from PyInstaller.depend.bindepend import get_imports
from PyInstaller.utils.hooks import collect_submodules, copy_metadata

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
    # Scans: pydicom finds the JPEG 2000 decoder (most discs' compression) through pylibjpeg's plugin entry points, which
    # live in the packages' metadata. Without it the app reads such a disc and can't draw a single image.
    *copy_metadata("pydicom"), *copy_metadata("pylibjpeg"), *copy_metadata("pylibjpeg-openjpeg"),
    *copy_metadata("python-gdcm"),      # its license, which has to come with it (NOTICE). NumPy's comes by itself
]
hidden = [*collect_submodules("app"), *collect_submodules("uvicorn"), *collect_submodules("zeroconf"), "ifaddr", "sqlcipher3.dbapi2", "sqlcipher3._sqlite3", "tray", "updater", "sites", "own_pages", "recovery", "joined_server",
          *collect_submodules("pylibjpeg"), *collect_submodules("openjpeg"),
          # GDCM, for JPEG Lossless and JPEG-LS discs: pydicom imports it only when such a file comes, so name it here.
          "gdcm", "_gdcm.gdcmswig"]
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
    # Microsoft's C++ runtime, which GDCM needs. PyInstaller takes it from the computer that builds the app, when that has
    # one, and only warns when it hasn't: then the app draws no JPEG Lossless or JPEG-LS scan on a computer without it.
    # python-gdcm brings its own, in a folder PyInstaller doesn't look in, so what's missing comes from there, and
    # msvcp140.dll always does: the app is the same whatever built it.
    runtime = re.compile(r"(msvcp|vcruntime|concrt)140(_\w+)?\.dll", re.IGNORECASE)
    brought = Path(distribution("python-gdcm").locate_file("bin"))
    needs = {name.lower() for _, path, kind in a.binaries for name, _ in get_imports(path) if runtime.fullmatch(name)}
    missing = needs - ({name.lower() for name, _, _ in a.binaries} - {"msvcp140.dll"})
    for name in missing:
        if not (brought / name).is_file():
            raise SystemExit(f"The app needs {name} (Microsoft's C++ runtime) and python-gdcm no longer brings it in {brought}. "
                             "Without it the app can't draw every scan on a computer that doesn't have it.")
    a.binaries = [b for b in a.binaries if b[0].lower() not in missing] + [(name, str(brought / name), "BINARY") for name in sorted(missing)]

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
               # Which commit of main it is, in a build between releases (scripts/latest_here.py).
               **({"SyntropyCommit": os.environ["SYNTROPY_COMMIT"]} if os.environ.get("SYNTROPY_COMMIT") else {}),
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
