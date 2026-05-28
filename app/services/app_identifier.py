"""Extract app name and version from binary files using established libraries."""

import os
import re
import struct
import zipfile
import plistlib
import tempfile
import tarfile


# ── APK (pyaxmlparser) ───────────────────────────────────────

def _identify_apk(filepath: str) -> dict:
    try:
        from pyaxmlparser import APK
        apk = APK(filepath)
        name = apk.application
        # Some APKs have application as a resource reference, try package fallback
        if not name or name.startswith("@"):
            # Try to get the app label from the manifest's application element
            name = apk.get_attribute_value("application", "label") or ""
            if not name or name.startswith("@"):
                name = ""
        if not name:
            # Use the last segment of the package name as fallback
            pkg = apk.package or ""
            name = pkg.split(".")[-1] if pkg else ""
        return {
            "name": name.strip() if name else "",
            "version": apk.version_name or "",
        }
    except Exception:
        return {}


# ── EXE (pefile) ─────────────────────────────────────────────

def _is_valid_app_name(name: str) -> bool:
    """Reject strings that are clearly installer UI text, not an app name."""
    if not name or len(name) < 2 or len(name) > 80:
        return False
    # Reject license/installer UI prompts
    junk = ["许可协议", "许可证", "请仔细阅读", "安装向导", "最终用户", "软件安装",
            "欢迎使用", "卸载", "阅读许可", "InstallShield", "License Agreement"]
    for j in junk:
        if j in name:
            return False
    # Reject text that looks like a sentence (has Chinese/English sentence punctuation)
    if re.search(r"[。！？，、；：!?,;:]", name):
        return False
    return True


def _identify_exe(filepath: str) -> dict:
    try:
        import pefile
        pe = pefile.PE(filepath)
        entries = {}
        version = None

        def _read_table(table):
            nonlocal version
            for k, v in getattr(table, "entries", {}).items():
                key = k.decode("utf-8", errors="ignore") if isinstance(k, bytes) else k
                val = v.decode("utf-8", errors="ignore") if isinstance(v, bytes) else v
                entries.setdefault(key, val)
                if key == "ProductVersion" and not version:
                    version = val
                elif key == "FileVersion" and not version:
                    version = val

        # Collect all entries from StringFileInfo → StringTable (VS_VERSIONINFO path)
        if hasattr(pe, "VS_VERSIONINFO"):
            for vs in pe.VS_VERSIONINFO:
                for sfi in getattr(vs, "StringFileInfo", []):
                    for table in getattr(sfi, "StringTable", []):
                        _read_table(table)

        # Collect from FileInfo → StringTable (older pefile / alternative path)
        if hasattr(pe, "FileInfo"):
            for fi in pe.FileInfo:
                for entry in (fi if hasattr(fi, "__iter__") else [fi]):
                    for table in getattr(entry, "StringTable", []):
                        _read_table(table)

        pe.close()

        # Pick name by priority: ProductName > FileDescription > InternalName
        name = None
        for key in ("ProductName", "FileDescription", "InternalName"):
            val = entries.get(key, "").strip()
            if _is_valid_app_name(val):
                name = val
                break

        return {
            "name": name.strip() if name else "",
            "version": version.strip() if version else "",
        }
    except Exception:
        return {}


# ── IPA (stdlib plistlib) ────────────────────────────────────

def _identify_ipa(filepath: str) -> dict:
    try:
        with zipfile.ZipFile(filepath, "r") as zf:
            plist_path = None
            for name in zf.namelist():
                if name.endswith("/Info.plist") and ("Payload" in name or "Applications" in name):
                    plist_path = name
                    break
            if not plist_path:
                # Fallback: find any Info.plist in an .app bundle
                for name in zf.namelist():
                    if ".app/" in name and name.endswith("/Info.plist"):
                        plist_path = name
                        break
            if not plist_path:
                return {}

            with zf.open(plist_path) as f:
                plist = plistlib.load(f)
                app_name = (
                    plist.get("CFBundleDisplayName")
                    or plist.get("CFBundleName")
                    or ""
                )
                version = (
                    plist.get("CFBundleShortVersionString")
                    or plist.get("CFBundleVersion")
                    or ""
                )
                return {
                    "name": app_name.strip() if isinstance(app_name, str) else str(app_name) if app_name else "",
                    "version": version.strip() if isinstance(version, str) else str(version) if version else "",
                }
    except Exception:
        return {}


# ── DMG (7z + plistlib) ───────────────────────────────────────

def _identify_dmg(filepath: str) -> dict:
    """Extract app name/version from a DMG.
    7z transparently handles the two-layer structure (partition map → HFS filesystem).
    We list the DMG directly (7z already shows inner HFS files), then extract just the
    ~5 KB Info.plist to a temp dir so we don't decompress the full .app bundle.
    """
    try:
        import subprocess

        # Step 1: list DMG — 7z already shows inner HFS files, find Info.plist
        result = subprocess.run(
            ["7z", "l", "-slt", filepath],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return {}

        plist_path = None
        for line in result.stdout.split("\n"):
            if line.startswith("Path = ") and ".app/Contents/Info.plist" in line:
                plist_path = line.split(" = ", 1)[1].strip()
                break

        if not plist_path:
            return {}

        # Step 2: extract just the Info.plist (~5 KB) to a temp dir
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                ["7z", "x", filepath, f"-o{tmp}", "--", plist_path, "-y"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            )
            extracted = os.path.join(tmp, plist_path)
            if not os.path.exists(extracted):
                return {}

            with open(extracted, "rb") as f:
                plist = plistlib.load(f)

            app_name = (
                plist.get("CFBundleDisplayName")
                or plist.get("CFBundleName")
                or ""
            )

            # Fall back to .app bundle directory name if plist name is too short
            # e.g. VS Code → plist gives "Code", but bundle dir is "Visual Studio Code"
            m = re.search(r"/([^/]+)\.app/", plist_path)
            if m:
                bundle_name = m.group(1).strip()
                if bundle_name and (not app_name or len(bundle_name) > len(str(app_name))):
                    app_name = bundle_name

            version = (
                plist.get("CFBundleShortVersionString")
                or plist.get("CFBundleVersion")
                or ""
            )
            return {
                "name": app_name.strip() if isinstance(app_name, str) else str(app_name) if app_name else "",
                "version": version.strip() if isinstance(version, str) else str(version) if version else "",
            }
    except Exception:
        return {}


# ── DEB (7z + tar) ───────────────────────────────────────────

def _identify_deb(filepath: str) -> dict:
    """Extract app name/version from a DEB package using 7z (macOS ar can't handle long filenames)."""
    try:
        import subprocess
        import gzip
        import lzma

        with tempfile.TemporaryDirectory() as tmp:
            # 7z can extract members from .deb directly
            for ctrl_name, opener in [("control.tar.gz", gzip), ("control.tar.xz", lzma)]:
                subprocess.run(
                    ["7z", "x", filepath, f"-o{tmp}", "--", ctrl_name, "-y"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10,
                )
                ctrl_compressed = os.path.join(tmp, ctrl_name)
                if not os.path.exists(ctrl_compressed) or os.path.getsize(ctrl_compressed) == 0:
                    continue

                ctrl_tar = os.path.join(tmp, "control.tar")
                with opener.open(ctrl_compressed, "rb") as comp:
                    with open(ctrl_tar, "wb") as out:
                        out.write(comp.read())

                name = None
                version = None
                display_name = None

                with tarfile.open(ctrl_tar, "r") as tf:
                    for member in tf.getmembers():
                        if member.name in ("./control", "control"):
                            f = tf.extractfile(member)
                            if f:
                                content = f.read().decode("utf-8", errors="ignore")
                                for line in content.split("\n"):
                                    if line.startswith("Package:"):
                                        name = line.split(":", 1)[1].strip()
                                    elif line.startswith("Version:"):
                                        version = line.split(":", 1)[1].strip()
                                    elif line.startswith("Name:"):
                                        display_name = line.split(":", 1)[1].strip()

                return {
                    "name": (display_name or name or "").strip(),
                    "version": (version or "").strip(),
                }

            return {}
    except Exception:
        return {}


# ── AppImage (7z → squashfs → .desktop) ─────────────────────

def _identify_appimage(filepath: str) -> dict:
    """Extract app name/version from an AppImage using 7z to read the .desktop file."""
    try:
        import subprocess

        # List squashfs contents via 7z
        result = subprocess.run(
            ["7z", "l", "-slt", filepath],
            capture_output=True, text=True, timeout=30,
        )
        if result.returncode != 0:
            return {}

        # Find .desktop files, prefer shorter paths under /applications/
        desktop_paths = []
        for line in result.stdout.split("\n"):
            if line.startswith("Path = ") and line.strip().endswith(".desktop"):
                p = line.split(" = ", 1)[1].strip()
                desktop_paths.append(p)

        if not desktop_paths:
            return {}

        def _desktop_rank(p):
            score = 0
            if "applications" in p.lower():
                score += 10
            score -= p.count("/")
            return score

        desktop_paths.sort(key=_desktop_rank, reverse=True)
        desktop_path = desktop_paths[0]

        # Extract just the .desktop file
        with tempfile.TemporaryDirectory() as tmp:
            subprocess.run(
                ["7z", "x", filepath, f"-o{tmp}", "--", desktop_path, "-y"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=30,
            )
            extracted = os.path.join(tmp, desktop_path)
            if not os.path.exists(extracted):
                return {}

            name = None
            version = ""
            with open(extracted, "r", encoding="utf-8", errors="ignore") as f:
                for line in f:
                    line = line.strip()
                    if line.startswith("Name=") and not name:
                        name = line.split("=", 1)[1].strip()
                    elif line.startswith("X-AppImage-Version="):
                        version = line.split("=", 1)[1].strip()

            if not name:
                return {}

            return {"name": name, "version": version}
    except Exception:
        return {}


# ── Main entry ───────────────────────────────────────────────

def identify_app(filepath: str) -> dict:
    """
    Auto-identify app name and version from binary.
    Returns {'name': str, 'version': str} or empty dict.
    """
    try:
        ext = os.path.splitext(filepath)[1].lower()
        if ext in (".exe", ".msi"):
            return _identify_exe(filepath)
        if ext in (".apk", ".aab"):
            return _identify_apk(filepath)
        if ext == ".dmg":
            return _identify_dmg(filepath)
        if ext == ".ipa":
            return _identify_ipa(filepath)
        if ext in (".deb", ".rpm"):
            return _identify_deb(filepath)
        if ext in (".appimage",):
            return _identify_appimage(filepath)
    except Exception:
        pass
    return {}
