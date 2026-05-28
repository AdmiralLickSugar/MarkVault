import os
from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.responses import RedirectResponse
from starlette.middleware.sessions import SessionMiddleware

from .config import Config
from .database import engine, Base
from .routes.auth_routes import router as auth_router
from .routes.app_routes import router as app_router
from .routes.admin_routes import router as admin_router
from .routes import templates

# Ensure data directories exist
os.makedirs(Config.UPLOAD_DIR, exist_ok=True)
os.makedirs(os.path.join(Config.STATIC_DIR, "icons"), exist_ok=True)

# Create database tables
Base.metadata.create_all(bind=engine)

app = FastAPI(title="MarkVault", version="1.0.0")

# Session middleware (stored in signed cookies)
app.add_middleware(
    SessionMiddleware,
    secret_key=Config.SECRET_KEY,
    max_age=Config.SESSION_MAX_AGE,
)

# Mount static files
app.mount("/static", StaticFiles(directory=Config.STATIC_DIR), name="static")

# Include routers
app.include_router(auth_router)
app.include_router(app_router)
app.include_router(admin_router)


@app.exception_handler(404)
async def not_found_handler(request: Request, exc):
    return templates.TemplateResponse(
        "base.html",
        {"request": request, "content": "<h2>页面不存在</h2><p><a href='/'>返回首页</a></p>"},
        status_code=404,
    )


@app.exception_handler(500)
async def server_error_handler(request: Request, exc):
    return templates.TemplateResponse(
        "base.html",
        {"request": request, "content": "<h2>服务器错误</h2><p>请稍后重试</p>"},
        status_code=500,
    )
