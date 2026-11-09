"""Cấu hình kết nối Cơ sở dữ liệu PostgreSQL + PostGIS (SQLAlchemy ORM).

Đóng vai trò 'Kẻ thông ngôn kho dữ liệu' giữa các Python Object và CSDL Quan hệ.
"""
import os
from pathlib import Path
from dotenv import load_dotenv
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Nạp file .env từ thư mục gốc dự án
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")

DB_USER = os.getenv("DB_USER", "dev_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "dev_password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "restaurent_db")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}",
)

# Khai báo lớp Base để các Model kế thừa
Base = declarative_base()


def get_engine():
    """Khởi tạo và trả về SQLAlchemy Engine kết nối CSDL."""
    return create_engine(
        DATABASE_URL,
        pool_pre_ping=True,  # Tự động kiểm tra sống còn của connection
        echo=False,          # Bật True nếu muốn in raw SQL log ra console
    )


# Quản lý phiên làm việc Session với Database
engine = get_engine()
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_db():
    """Dependency cung cấp session kết nối CSDL cho FastAPI endpoint hoặc services."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
