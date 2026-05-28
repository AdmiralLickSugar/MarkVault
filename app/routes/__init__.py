from fastapi.templating import Jinja2Templates
from fastapi.responses import RedirectResponse
from ..config import Config

from markupsafe import Markup
from ..services.classifier import classify_platform as _classify_platform
from ..services.scraper import PLATFORM_COLORS

PLATFORM_ICONS = {
    "Windows": "/static/icons/platform-windows.svg",
    "macOS": "/static/icons/platform-macos.svg",
    "Android": "/static/icons/platform-android.svg",
    "iOS": "/static/icons/platform-ios.svg",
    "Linux": "/static/icons/platform-linux.svg",
}


def _platform_icon_img(name: str, size: int = 18) -> str:
    path = PLATFORM_ICONS.get(name)
    if not path:
        return ""
    return Markup(
        f'<img src="{path}" class="platform-inline-icon" '
        f'width="{size}" height="{size}" alt="{name}">'
    )


templates = Jinja2Templates(directory=Config.TEMPLATE_DIR)
templates.env.globals["classify_platform"] = _classify_platform
templates.env.globals["platform_icon"] = _platform_icon_img


def _app_platforms(app) -> list:
    """Return sorted unique platforms for an app based on its versions."""
    if app.versions:
        seen = set()
        for v in app.versions:
            p = _classify_platform(v.file_name)
            if p and p not in seen:
                seen.add(p)
        return sorted(seen)
    # Fallback: parse stored platform field (may be comma-separated)
    if app.platform:
        raw = app.platform.replace("跨平台", "")
        parts = [p.strip() for p in raw.split(",") if p.strip()]
        return sorted(set(parts))
    return []


templates.env.globals["app_platforms"] = _app_platforms


def _platform_color(name: str) -> str:
    return PLATFORM_COLORS.get(name, "#6366F1")


templates.env.globals["platform_color"] = _platform_color


def get_current_user(request, db):
    from ..models import User

    user_id = request.session.get("user_id")
    if not user_id:
        return None
    return db.query(User).filter(User.id == user_id).first()


def require_login(request, db):
    user = get_current_user(request, db)
    if not user:
        return None, RedirectResponse("/auth/login", status_code=302)
    return user, None


def require_admin(request, db):
    user, redirect = require_login(request, db)
    if redirect:
        return None, redirect
    if not user.is_admin:
        return None, RedirectResponse("/", status_code=302)
    return user, None


def flash(request, message: str, category: str = "info"):
    """Store a flash message in session for one-time display."""
    flashes = request.session.get("_flashes", [])
    flashes.append({"message": message, "category": category})
    request.session["_flashes"] = flashes


def get_flashes(request):
    """Get and clear flash messages from session."""
    return request.session.pop("_flashes", [])

