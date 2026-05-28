import os
import shutil
import uuid
from fastapi import APIRouter, Request, Form, Depends, UploadFile, File
from fastapi.responses import RedirectResponse, JSONResponse
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import App, AppVersion, User
from ..services.scraper import scrape_app_info, generate_letter_icon, scrape_icon_url
from ..services.classifier import classify_platform
from ..config import Config
from . import templates, require_admin, get_current_user, flash, get_flashes

router = APIRouter(prefix="/admin", tags=["admin"])


@router.get("/apps")
async def admin_apps(
    request: Request,
    db: Session = Depends(get_db),
):
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    apps = db.query(App).order_by(App.updated_at.desc()).all()
    return templates.TemplateResponse(
        "admin.html",
        {
            "request": request,
            "user": user,
            "apps": apps,
            "flashes": get_flashes(request),
        },
    )


@router.post("/apps/{app_id}/delete")
async def delete_app(
    request: Request,
    app_id: int,
    db: Session = Depends(get_db),
):
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    app = db.query(App).filter(App.id == app_id).first()
    if app:
        app_dir = os.path.join(Config.UPLOAD_DIR, str(app.id))
        if os.path.exists(app_dir):
            shutil.rmtree(app_dir)
        db.delete(app)
        db.commit()
        flash(request, f"已删除「{app.name}」", "success")
    return RedirectResponse("/admin/apps", status_code=302)


@router.post("/apps/{app_id}/edit")
async def edit_app(
    request: Request,
    app_id: int,
    db: Session = Depends(get_db),
    name: str = Form(...),
    description: str = Form(default=""),
    platform: str = Form(default=""),
    category: str = Form(default=""),
    rescrape: bool = Form(default=False),
    icon: UploadFile | None = File(default=None),
):
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    app = db.query(App).filter(App.id == app_id).first()
    if not app:
        return RedirectResponse("/admin/apps", status_code=302)

    app.name = name.strip()
    app.description = description.strip()
    app.platform = platform.strip()
    app.category = category.strip()

    if icon and icon.filename:
        icon_dir = os.path.join(Config.STATIC_DIR, "icons")
        os.makedirs(icon_dir, exist_ok=True)
        ext = os.path.splitext(icon.filename)[1] or ".png"
        icon_filename = f"custom_{app_id}_{uuid.uuid4().hex[:6]}{ext}"
        icon_path_local = os.path.join(icon_dir, icon_filename)
        content = await icon.read()
        with open(icon_path_local, "wb") as f:
            f.write(content)
        app.icon_path = f"/static/icons/{icon_filename}"
    elif rescrape and name.strip():
        new_desc = await scrape_app_info(name.strip(), app.platform)
        if new_desc:
            app.description = new_desc
        real_icon = await scrape_icon_url(name.strip())
        if real_icon:
            app.icon_path = real_icon
        else:
            app.icon_path = generate_letter_icon(name.strip(), app.platform)

    db.commit()
    flash(request, f"已更新「{name.strip()}」的信息", "success")
    return RedirectResponse("/admin/apps", status_code=302)


@router.get("/apps/{app_id}/versions")
async def get_app_versions(
    request: Request,
    app_id: int,
    db: Session = Depends(get_db),
):
    """Return JSON list of versions for an app (admin only)."""
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    app = db.query(App).filter(App.id == app_id).first()
    if not app:
        return JSONResponse([], status_code=404)
    versions = []
    for v in app.versions:
        versions.append({
            "id": v.id,
            "version": v.version,
            "file_name": v.file_name,
            "file_size": v.file_size,
            "platform": classify_platform(v.file_name),
            "uploaded_at": v.uploaded_at.strftime("%Y-%m-%d %H:%M"),
        })
    return JSONResponse(versions)


@router.post("/versions/{version_id}/edit")
async def edit_version(
    request: Request,
    version_id: int,
    new_version: str = Form(...),
    db: Session = Depends(get_db),
):
    """Edit a version's version number."""
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    version = db.query(AppVersion).filter(AppVersion.id == version_id).first()
    if not version:
        flash(request, "版本不存在", "error")
        return RedirectResponse("/admin/apps", status_code=302)
    version.version = new_version.strip() or "unknown"
    db.commit()
    flash(request, f"版本号已更新为 {version.version}", "success")
    return RedirectResponse("/admin/apps", status_code=302)


@router.get("/users")
async def admin_users(
    request: Request,
    db: Session = Depends(get_db),
):
    admin, redirect = require_admin(request, db)
    if redirect:
        return redirect
    users = db.query(User).order_by(User.created_at.desc()).all()
    return templates.TemplateResponse(
        "admin_users.html",
        {
            "request": request,
            "user": admin,
            "users": users,
            "flashes": get_flashes(request),
        },
    )


@router.post("/users/{user_id}/toggle-download")
async def toggle_download(
    request: Request,
    user_id: int,
    db: Session = Depends(get_db),
):
    _, redirect = require_admin(request, db)
    if redirect:
        return redirect
    target = db.query(User).filter(User.id == user_id).first()
    if target:
        target.can_download = not target.can_download
        db.commit()
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/users/{user_id}/toggle-admin")
async def toggle_admin(
    request: Request,
    user_id: int,
    db: Session = Depends(get_db),
):
    admin, redirect = require_admin(request, db)
    if redirect:
        return redirect
    if admin.id == user_id:
        return RedirectResponse("/admin/users", status_code=302)
    target = db.query(User).filter(User.id == user_id).first()
    if target:
        target.is_admin = not target.is_admin
        db.commit()
    return RedirectResponse("/admin/users", status_code=302)


@router.post("/versions/{version_id}/delete")
async def delete_version(
    request: Request,
    version_id: int,
    db: Session = Depends(get_db),
):
    user, redirect = require_admin(request, db)
    if redirect:
        return redirect
    version = db.query(AppVersion).filter(AppVersion.id == version_id).first()
    if not version:
        flash(request, "版本不存在", "error")
        return RedirectResponse("/admin/apps", status_code=302)

    app_id = version.app_id
    ver_name = version.version
    file_name = version.file_name
    if os.path.exists(version.file_path):
        os.remove(version.file_path)
    db.delete(version)
    db.commit()

    # Recompute app platform list from remaining versions
    app = db.query(App).filter(App.id == app_id).first()
    if app:
        all_platforms = set()
        for v in app.versions:
            vp = classify_platform(v.file_name)
            if vp:
                all_platforms.add(vp)
        app.platform = ",".join(sorted(all_platforms)) if all_platforms else ""
        db.commit()

    flash(request, f"已删除版本 {ver_name}（{file_name}）", "success")
    return RedirectResponse("/admin/apps", status_code=302)
