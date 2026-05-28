import os
import re
import shutil
import subprocess
import tempfile
import uuid
import zipfile
from ..config import Config


def _icon_output_path(original_filename: str, ext: str = ".png") -> str:
    icon_dir = os.path.join(Config.STATIC_DIR, "icons")
    os.makedirs(icon_dir, exist_ok=True)
    name = f"extracted_{uuid.uuid4().hex[:8]}{ext}"
    return os.path.join(icon_dir, name)


def _best_file(directory: str, extensions: tuple[str, ...]) -> str | None:
    """Pick the largest file matching one of the extensions."""
    best = None
    best_size = 0
    try:
        for f in os.listdir(directory):
            if f.lower().endswith(extensions):
                fp = os.path.join(directory, f)
                sz = os.path.getsize(fp)
                if sz > best_size:
                    best_size = sz
                    best = fp
    except OSError:
        pass
    return best


def extract_icon_from_exe(filepath: str) -> str | None:
    """Use wrestool (icoutils) to extract group icons from a PE file."""
    try:
        tmp = tempfile.mkdtemp()
        result = subprocess.run(
            ["wrestool", "-x", "--type=14", filepath, "-o", tmp],
            capture_output=True,
            timeout=30,
        )
        if result.returncode != 0:
            shutil.rmtree(tmp, ignore_errors=True)
            return None

        ico = _best_file(tmp, (".ico",))
        if not ico:
            shutil.rmtree(tmp, ignore_errors=True)
            return None

        dest = _icon_output_path(os.path.basename(filepath), ".ico")
        shutil.copy2(ico, dest)
        shutil.rmtree(tmp, ignore_errors=True)
        return dest
    except Exception:
        return None


def extract_icon_from_apk(filepath: str) -> str | None:
    """Extract the highest-resolution launcher icon from an APK."""
    try:
        candidates = []
        with zipfile.ZipFile(filepath, "r") as zf:
            for name in zf.namelist():
                lower = name.lower()
                if "ic_launcher" in lower and name.endswith(".png"):
                    priority = 0
                    match = re.search(r"mipmap-(\w+)", name, re.I)
                    if match:
                        dpi = match.group(1).lower()
                        if "xxxhdpi" in dpi:
                            priority = 5
                        elif "xxhdpi" in dpi:
                            priority = 4
                        elif "xhdpi" in dpi:
                            priority = 3
                        elif "hdpi" in dpi:
                            priority = 2
                        elif "mdpi" in dpi:
                            priority = 1
                    candidates.append((priority, name))

            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                icon_data = zf.read(candidates[0][1])
                dest = _icon_output_path(os.path.basename(filepath), ".png")
                with open(dest, "wb") as f:
                    f.write(icon_data)
                return dest
        return None
    except Exception:
        return None


def extract_icon_from_ipa(filepath: str) -> str | None:
    """Extract app icon from an IPA."""
    try:
        candidates = []
        with zipfile.ZipFile(filepath, "r") as zf:
            for name in zf.namelist():
                lower = name.lower()
                if "appicon" in lower and name.endswith(".png"):
                    size_score = 0
                    match = re.search(r"(\d+)x(\d+)", name)
                    if match:
                        size_score = int(match.group(1)) * int(match.group(2))
                    candidates.append((size_score, name))

            if candidates:
                candidates.sort(key=lambda x: x[0], reverse=True)
                icon_data = zf.read(candidates[0][1])
                dest = _icon_output_path(os.path.basename(filepath), ".png")
                with open(dest, "wb") as f:
                    f.write(icon_data)
                return dest
        return None
    except Exception:
        return None


def extract_icon(filepath: str) -> str | None:
    """Extract embedded icon. Returns local filesystem path or None."""
    ext = os.path.splitext(filepath)[1].lower()
    if ext == ".exe":
        return extract_icon_from_exe(filepath)
    elif ext == ".apk":
        return extract_icon_from_apk(filepath)
    elif ext == ".ipa":
        return extract_icon_from_ipa(filepath)
    return None
