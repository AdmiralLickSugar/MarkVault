import os

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("DATA_DIR", os.path.join(os.path.dirname(BASE_DIR), "data"))


class Config:
    SECRET_KEY: str = os.environ.get("SECRET_KEY", "markvault-secret-change-in-production")
    DATABASE_URL: str = os.environ.get("DATABASE_URL", f"sqlite:///{os.path.join(DATA_DIR, 'markvault.db')}")
    UPLOAD_DIR: str = os.environ.get("UPLOAD_DIR", os.path.join(DATA_DIR, "uploads"))
    MAX_UPLOAD_SIZE: int = int(os.environ.get("MAX_UPLOAD_SIZE", str(2 * 1024 * 1024 * 1024)))
    SESSION_MAX_AGE: int = 60 * 60 * 24 * 7
    STATIC_DIR: str = os.path.join(BASE_DIR, "static")
    TEMPLATE_DIR: str = os.path.join(BASE_DIR, "templates")
    ICON_DIR: str = os.path.join(STATIC_DIR, "icons")
