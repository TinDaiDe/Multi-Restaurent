"""Cấu hình kết nối Cơ sở dữ liệu PostgreSQL + PostGIS sử dụng SQLAlchemy ORM.

Module này thiết lập Engine kết nối, quản lý phiên làm việc (Session)
và cung cấp dependency get_db cho các API endpoints.
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Nạp file .env từ thư mục gốc dự án (nếu có)
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

# Đọc cấu hình từ biến môi trường hoặc dùng giá trị mặc định của Docker container
DB_USER = os.getenv("DB_USER", "dev_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "dev_password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "restaurent_db")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
)

Base = declarative_base()


def get_engine():
    """Khởi tạo và trả về SQLAlchemy Engine kết nối CSDL."""
    return create_engine(DATABASE_URL, pool_pre_ping=True)


engine = get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """Dependency cung cấp db session cho FastAPI endpoint."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
