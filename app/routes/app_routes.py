import os
import re
import uuid
from fastapi import APIRouter, BackgroundTasks, Request, Form, Depends, UploadFile, File, Query
from fastapi.responses import RedirectResponse, FileResponse, JSONResponse
from sqlalchemy.orm import Session
from sqlalchemy import or_
from ..database import get_db, SessionLocal
from ..models import App, AppVersion, User
from ..services.classifier import classify_platform, classify_category
from ..services.scraper import scrape_app_info, generate_letter_icon, scrape_icon_url, find_canonical_name
from ..services.icon_extractor import extract_icon
from ..services.app_identifier import identify_app
from ..config import Config
from . import templates, require_login, get_current_user, flash, get_flashes

router = APIRouter(tags=["apps"])


def _parse_version(ver_str: str) -> tuple:
    """Parse version string to comparable tuple. 'unknown' → (0,)."""
    if not ver_str or ver_str == "unknown":
        return (0,)
    parts = []
    for p in ver_str.split("."):
        try:
            parts.append(int(p))
        except ValueError:
            m = re.match(r"(\d+)", p)
            parts.append(int(m.group(1)) if m else 0)
    return tuple(parts)


def _normalize_name(name: str) -> str:
    """Strip common installer/launcher suffixes from auto-identified names."""
    name = name.strip()
    name = re.sub(r'\s+(Setup|Installer|安装程序|Launcher)\s*$', '', name, flags=re.IGNORECASE)
    name = re.sub(r'\s*\((x86|x64|arm64|ia64|32-bit|64-bit)\)\s*$', '', name, flags=re.IGNORECASE)
    return name.strip()


async def _background_scrape(app_id: int, app_name: str, platform: str, user_description: str):
    """Run expensive scraping in background after upload response is sent."""
    db = SessionLocal()
    try:
        app = db.query(App).filter(App.id == app_id).first()
        if not app:
            return

        # Try to find a canonical name (e.g. "QQMusic" → "QQ音乐") and merge/rename
        canonical = await find_canonical_name(app_name)
        if canonical and canonical != app.name:
            # Strip iTunes tagline suffix ("QQ音乐 - 听我想听" → "QQ音乐")
            canonical_clean = re.sub(r"\s+[-–—]\s+.+$", "", canonical).strip()
            if not canonical_clean:
                canonical_clean = canonical

            merged = False
            for existing in db.query(App).all():
                if existing.id == app.id:
                    continue
                en = existing.name.strip()
                cn = canonical_clean
                if en == cn or en in cn or cn in en:
                    # Merge current app into existing (prefer existing's icon/description)
                    for v in app.versions:
                        v.app_id = existing.id
                    all_platforms = set()
                    for v in existing.versions:
                        vp = classify_platform(v.file_name)
                        if vp:
                            all_platforms.add(vp)
                    existing.platform = ",".join(sorted(all_platforms)) if all_platforms else existing.platform
                    # Commit FK changes first so cascade="all, delete-orphan"
                    # doesn't delete the versions we just moved
                    db.commit()
                    db.delete(app)
                    db.commit()
                    db.refresh(existing)
                    app = existing
                    # Don't overwrite existing description with this app's user input
                    user_description = ""
                    merged = True
                    break

            if not merged:
                # Only rename if the canonical name is better:
                # longer, or contains CJK when the original doesn't
                old_has_cjk = bool(re.search(r"[一-鿿]", app.name))
                new_has_cjk = bool(re.search(r"[一-鿿]", canonical_clean))
                if len(canonical_clean) > len(app.name) or (new_has_cjk and not old_has_cjk):
                    app.name = canonical_clean
                    db.commit()
                    db.refresh(app)

        # Scrape icon (priority: iTunes → Wikidata → binary extract)
        real_icon = await scrape_icon_url(app.name)
        if real_icon:
            current_rank = _icon_rank(app.icon_path)
            new_rank = _icon_rank(real_icon)
            if new_rank > current_rank:
                app.icon_path = real_icon

        # If still no good icon, try binary extraction
        if not _icon_rank(app.icon_path) >= 3:
            for v in app.versions:
                if os.path.exists(v.file_path):
                    extracted = extract_icon(v.file_path)
                    if extracted:
                        new_path = f"/static/icons/{os.path.basename(extracted)}"
                        if _icon_rank(new_path) > _icon_rank(app.icon_path):
                            app.icon_path = new_path
                        break

        # Scrape description if not provided by user
        if not user_description.strip():
            desc = await scrape_app_info(app.name, platform)
            if desc:
                app.description = desc

        db.commit()
    except Exception:
        db.rollback()
    finally:
        db.close()


def _icon_rank(p: str) -> int:
    if not p:
        return 0
    if "mzstatic" in p or "itunes" in p:
        return 4
    if p.startswith("http"):
        return 3
    if p.endswith(".svg"):
        return 1
    return 2


@router.get("/")
async def index(
    request: Request,
    q: str = Query(default=""),
    platform: str = Query(default=""),
    category: str = Query(default=""),
    db: Session = Depends(get_db),
):
    user = get_current_user(request, db)
    query = db.query(App)

    if q:
        query = query.filter(App.name.ilike(f"%{q}%"))
    if platform:
        query = query.filter(App.platform.like(f"%{platform}%"))
    if category:
        query = query.filter(App.category == category)

    apps = query.order_by(App.updated_at.desc()).all()

    # Collect distinct individual platforms from comma-separated values
    platform_set = set()
    for row in db.query(App.platform).all():
        if row[0]:
            for p in row[0].split(","):
                p = p.strip()
                if p and p != "跨平台":
                    platform_set.add(p)
    platforms = sorted(platform_set)
    categories = [row[0] for row in db.query(App.category).distinct() if row[0]]

    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "user": user,
            "apps": apps,
            "q": q,
            "platform": platform,
            "category": category,
            "platforms": platforms,
            "categories": categories,
            "flashes": get_flashes(request),
        },
    )


@router.get("/app/{app_id}")
async def app_detail(
    request: Request,
    app_id: int,
    db: Session = Depends(get_db),
):
    user = get_current_user(request, db)
    app = db.query(App).filter(App.id == app_id).first()
    if not app:
        return templates.TemplateResponse(
            "base.html",
            {"request": request, "user": user, "content": "应用不存在"},
            status_code=404,
        )

    # Group versions by platform, keep the latest per platform (by version number)
    platform_versions = {}
    for v in app.versions:
        vp = classify_platform(v.file_name)
        if vp not in platform_versions or _parse_version(v.version) > _parse_version(platform_versions[vp].version):
            platform_versions[vp] = v

    # Build version groups: per-platform sorted list, latest marked
    groups = {}
    for v in app.versions:
        vp = classify_platform(v.file_name)
        groups.setdefault(vp, []).append(v)
    for vp in groups:
        groups[vp].sort(key=lambda x: _parse_version(x.version), reverse=True)
    # Sort groups by platform name for consistent display
    version_groups = sorted(groups.items(), key=lambda x: x[0])

    return templates.TemplateResponse(
        "detail.html",
        {
            "request": request,
            "user": user,
            "app": app,
            "version_groups": version_groups,
            "platform_versions": dict(sorted(platform_versions.items())),
            "flashes": get_flashes(request),
        },
    )


@router.get("/app/{app_id}/download/{version_id}")
async def download_version(
    request: Request,
    app_id: int,
    version_id: int,
    db: Session = Depends(get_db),
):
    user, redirect = require_login(request, db)
    if redirect:
        return redirect
    if not user.can_download:
        return templates.TemplateResponse(
            "base.html",
            {"request": request, "user": user, "content": "您的下载权限已被管理员禁用"},
            status_code=403,
        )

    version = (
        db.query(AppVersion)
        .filter(AppVersion.id == version_id, AppVersion.app_id == app_id)
        .first()
    )
    if not version or not os.path.exists(version.file_path):
        return templates.TemplateResponse(
            "base.html",
            {"request": request, "user": user, "content": "文件不存在"},
            status_code=404,
        )

    return FileResponse(
        path=version.file_path,
        filename=version.file_name,
        media_type="application/octet-stream",
    )


@router.get("/upload")
async def upload_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = require_login(request, db)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "upload.html",
        {"request": request, "user": user},
    )


@router.get("/upload/check")
async def check_duplicate(
    filename: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """Check if a filename already exists — called before upload to avoid wasting bandwidth."""
    if not filename:
        return JSONResponse({"duplicate": False})
    exists = db.query(AppVersion).filter(AppVersion.file_name == filename).first()
    if exists:
        return JSONResponse({"duplicate": True, "message": f"软件包「{filename}」已存在，请勿重复上传"})
    return JSONResponse({"duplicate": False})


@router.post("/upload")
async def upload(
    request: Request,
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    name: str = Form(default=""),
    version: str = Form(default=""),
    description: str = Form(default=""),
    db: Session = Depends(get_db),
):
    user, redirect = require_login(request, db)
    if redirect:
        return redirect

    is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"

    # Check duplicate filename before saving
    existing_version = db.query(AppVersion).filter(AppVersion.file_name == file.filename).first()
    if existing_version:
        msg = f"软件包「{file.filename}」已存在，请勿重复上传"
        if is_ajax:
            return JSONResponse({"error": msg}, status_code=409)
        return templates.TemplateResponse(
            "upload.html",
            {"request": request, "user": user, "error": msg},
            status_code=409,
        )

    # Step 1: Save file first
    app_dir = os.path.join(Config.UPLOAD_DIR, "tmp")
    os.makedirs(app_dir, exist_ok=True)
    tmp_path = os.path.join(app_dir, f"{uuid.uuid4().hex}_{file.filename}")
    content = await file.read()
    with open(tmp_path, "wb") as f:
        f.write(content)

    platform = classify_platform(file.filename)
    ext = os.path.splitext(file.filename)[1].lower()

    # Step 2: Determine app name and version - auto-identify from binary or use user input
    auto_version = ""
    if not name.strip():
        info = identify_app(tmp_path)
        if info.get("name"):
            name = _normalize_name(info["name"])
            auto_version = info.get("version", "").strip()
        elif ext in (".dmg", ".appimage"):
            # DMG/AppImage can't be auto-identified, fall back to filename hint
            hint = os.path.splitext(file.filename)[0]
            hint = re.sub(r"[-_ ]*v?\d+[.\d]*.*$", "", hint).strip()
            if not hint or len(hint) < 2:
                label = {"dmg": "DMG", "appimage": "AppImage"}.get(ext.lstrip("."), ext)
                if is_ajax:
                    return JSONResponse(
                        {"error": f"{label} 文件无法自动识别应用名称，请手动填写"},
                        status_code=400,
                    )
                return templates.TemplateResponse(
                    "upload.html",
                    {
                        "request": request,
                        "user": user,
                        "error": f"{label} 文件无法自动识别应用名称，请手动填写应用名称。",
                    },
                    status_code=400,
                )
            name = hint
    else:
        # User provided name, still try to extract version from binary
        info = identify_app(tmp_path)
        if info.get("version"):
            auto_version = info["version"].strip()

    if not name.strip():
        if is_ajax:
            return JSONResponse(
                {"error": "无法自动识别应用名称，请手动填写"}, status_code=400
            )
        return templates.TemplateResponse(
            "upload.html",
            {
                "request": request,
                "user": user,
                "error": "无法自动识别应用名称，请手动填写。",
            },
            status_code=400,
        )

    # Auto-fill version if not provided by user
    if not version.strip() and auto_version:
        version = auto_version

    category = classify_category(name)
    file_size = len(content)

    # Step 3: Generate letter avatar immediately (scraping happens in background)
    icon_path = generate_letter_icon(name, platform)

    # Step 4: Create or merge app (same app from different platforms may have slightly different names)
    app = db.query(App).filter(App.name == name).first()
    if not app:
        # Check for similar-named existing app (one name contains the other)
        for existing in db.query(App).all():
            en = existing.name.strip()
            nn = name.strip()
            if en != nn and (en in nn or nn in en):
                app = existing
                # Prefer the longer, more descriptive name
                if len(nn) > len(en):
                    app.name = nn
                break

    if not app:
        app = App(
            name=name,
            description=description or "",
            icon_path=icon_path,
            platform=platform,
            category=category,
            uploader_id=user.id,
        )
        db.add(app)
        db.commit()
        db.refresh(app)
    else:
        if not app.description and description:
            app.description = description
        if _icon_rank(icon_path) > _icon_rank(app.icon_path):
            app.icon_path = icon_path
        db.commit()

    # Step 5: Move file to final location
    ver_str = version.strip() or "unknown"
    final_dir = os.path.join(Config.UPLOAD_DIR, str(app.id))
    os.makedirs(final_dir, exist_ok=True)

    safe_filename = f"{uuid.uuid4().hex}_{file.filename}"
    final_path = os.path.join(final_dir, safe_filename)
    os.rename(tmp_path, final_path)

    app_version = AppVersion(
        app_id=app.id,
        version=ver_str,
        file_path=final_path,
        file_name=file.filename,
        file_size=file_size,
        uploader_id=user.id,
    )
    db.add(app_version)

    if description:
        app.description = description
    db.commit()
    db.refresh(app)
    all_platforms = set()
    for v in app.versions:
        vp = classify_platform(v.file_name)
        if vp:
            all_platforms.add(vp)
    app.platform = ",".join(sorted(all_platforms)) if all_platforms else platform
    db.commit()

    # Step 6: Schedule background scraping (iTunes icon + Wikipedia description)
    background_tasks.add_task(_background_scrape, app.id, name, platform, description)

    if is_ajax:
        return JSONResponse({"redirect": f"/app/{app.id}"})
    flash(request, f"上传成功！已自动识别为「{name}」", "success")
    return RedirectResponse(f"/app/{app.id}", status_code=302)


@router.get("/app/{app_id}/repair-icon")
async def repair_icon(app_id: int, db: Session = Depends(get_db)):
    """Called when an external icon URL fails to load. Try binary extraction first."""
    app = db.query(App).filter(App.id == app_id).first()
    if not app:
        return JSONResponse({"icon_path": ""}, status_code=404)

    # Try extract from binary versions
    for v in app.versions:
        if os.path.exists(v.file_path):
            icon = extract_icon(v.file_path)
            if icon:
                new_path = f"/static/icons/{os.path.basename(icon)}"
                app.icon_path = new_path
                db.commit()
                return JSONResponse({"icon_path": new_path})

    # Last resort: letter avatar
    plat = ""
    for v in app.versions:
        plat = classify_platform(v.file_name)
        if plat:
            break
    letter_icon = generate_letter_icon(app.name, plat)
    app.icon_path = letter_icon
    db.commit()
    return JSONResponse({"icon_path": letter_icon})


@router.get("/search")
async def search_suggestions(
    q: str = Query(default=""),
    db: Session = Depends(get_db),
):
    """Simple JSON search for autocomplete."""
    if not q or len(q) < 1:
        return []
    apps = db.query(App).filter(App.name.ilike(f"%{q}%")).limit(8).all()
    return [{"id": a.id, "name": a.name, "platform": a.platform} for a in apps]


@router.get("/settings")
async def settings_page(request: Request, db: Session = Depends(get_db)):
    user, redirect = require_login(request, db)
    if redirect:
        return redirect
    return templates.TemplateResponse(
        "settings.html",
        {"request": request, "user": user, "flashes": get_flashes(request)},
    )


@router.post("/settings")
async def update_settings(
    request: Request,
    new_username: str = Form(default=""),
    current_password: str = Form(default=""),
    new_password: str = Form(default=""),
    db: Session = Depends(get_db),
):
    from ..auth import verify_password, hash_password

    user, redirect = require_login(request, db)
    if redirect:
        return redirect

    if not current_password:
        flash(request, "请输入当前密码以确认修改", "error")
        return RedirectResponse("/settings", status_code=302)

    if not verify_password(current_password, user.password_hash):
        flash(request, "当前密码错误", "error")
        return RedirectResponse("/settings", status_code=302)

    if new_username.strip() and new_username.strip() != user.username:
        if len(new_username.strip()) < 2 or len(new_username.strip()) > 50:
            flash(request, "用户名长度需在2-50字符之间", "error")
            return RedirectResponse("/settings", status_code=302)
        existing = (
            db.query(User).filter(User.username == new_username.strip()).first()
        )
        if existing:
            flash(request, "用户名已被占用", "error")
            return RedirectResponse("/settings", status_code=302)
        user.username = new_username.strip()

    if new_password.strip():
        if len(new_password) < 4:
            flash(request, "新密码至少4位", "error")
            return RedirectResponse("/settings", status_code=302)
        user.password_hash = hash_password(new_password)

    db.commit()
    flash(request, "设置已更新", "success")
    return RedirectResponse("/settings", status_code=302)
