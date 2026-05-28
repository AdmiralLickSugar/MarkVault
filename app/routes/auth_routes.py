from fastapi import APIRouter, Request, Form, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session
from ..database import get_db
from ..models import User
from ..auth import hash_password, verify_password
from . import templates

router = APIRouter(prefix="/auth", tags=["auth"])


@router.get("/login")
async def login_page(request: Request):
    return templates.TemplateResponse("login.html", {"request": request})


@router.post("/login")
async def login(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    user = db.query(User).filter(User.username == username).first()
    if not user or not verify_password(password, user.password_hash):
        return templates.TemplateResponse(
            "login.html",
            {"request": request, "error": "用户名或密码错误"},
            status_code=401,
        )
    request.session["user_id"] = user.id
    return RedirectResponse("/", status_code=302)


@router.get("/register")
async def register_page(request: Request):
    return templates.TemplateResponse("register.html", {"request": request})


@router.post("/register")
async def register(
    request: Request,
    username: str = Form(...),
    password: str = Form(...),
    db: Session = Depends(get_db),
):
    if len(username) < 2 or len(username) > 50:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "用户名长度需在2-50字符之间"},
            status_code=400,
        )
    if len(password) < 4:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "密码长度至少4位"},
            status_code=400,
        )
    existing = db.query(User).filter(User.username == username).first()
    if existing:
        return templates.TemplateResponse(
            "register.html",
            {"request": request, "error": "用户名已存在"},
            status_code=400,
        )

    is_first_user = db.query(User).count() == 0
    user = User(
        username=username,
        password_hash=hash_password(password),
        is_admin=is_first_user,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    request.session["user_id"] = user.id
    if is_first_user:
        request.session["_flashes"] = [
            {"message": "注册成功！您是首位用户，已自动成为管理员。点击导航栏「⚙ 管理」进入后台。", "category": "success"}
        ]
    else:
        request.session["_flashes"] = [
            {"message": "注册成功！", "category": "success"}
        ]
    return RedirectResponse("/", status_code=302)


@router.get("/logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse("/auth/login", status_code=302)
