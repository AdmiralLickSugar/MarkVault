from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime, Text, ForeignKey
from sqlalchemy.orm import relationship
from .database import Base


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String(50), unique=True, index=True, nullable=False)
    password_hash = Column(String(128), nullable=False)
    is_admin = Column(Boolean, default=False)
    can_download = Column(Boolean, default=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    apps = relationship("App", back_populates="uploader", cascade="all, delete-orphan")


class App(Base):
    __tablename__ = "apps"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(200), index=True, nullable=False)
    description = Column(Text, default="")
    icon_path = Column(String(500), default="")
    platform = Column(String(50), default="")
    category = Column(String(50), default="其他")
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    uploader_id = Column(Integer, ForeignKey("users.id"))

    uploader = relationship("User", back_populates="apps")
    versions = relationship(
        "AppVersion",
        back_populates="app",
        cascade="all, delete-orphan",
        order_by="AppVersion.uploaded_at.desc()",
    )


class AppVersion(Base):
    __tablename__ = "app_versions"

    id = Column(Integer, primary_key=True, index=True)
    app_id = Column(Integer, ForeignKey("apps.id"), nullable=False)
    version = Column(String(100), default="unknown")
    file_path = Column(String(500), nullable=False)
    file_name = Column(String(300), nullable=False)
    file_size = Column(Integer, default=0)
    uploaded_at = Column(DateTime, default=datetime.utcnow)
    uploader_id = Column(Integer, ForeignKey("users.id"))

    app = relationship("App", back_populates="versions")
    uploader = relationship("User")
