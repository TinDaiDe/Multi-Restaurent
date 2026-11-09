"""Cấu hình kết nối Cơ sở dữ liệu PostgreSQL + PostGIS (SQLAlchemy)."""
import os
from sqlalchemy import create_engine
from sqlalchemy.orm import declarative_base, sessionmaker

# Đọc cấu hình từ biến môi trường hoặc dùng giá trị mặc định của Docker container
DB_USER = os.getenv("DB_USER", "dev_user")
DB_PASSWORD = os.getenv("DB_PASSWORD", "dev_password")
DB_HOST = os.getenv("DB_HOST", "localhost")
DB_PORT = os.getenv("DB_PORT", "5432")
DB_NAME = os.getenv("DB_NAME", "restaurent_db")

DATABASE_URL = os.getenv(
    "DATABASE_URL",
    f"postgresql+psycopg2://{DB_USER}:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/{DB_NAME}"
)

Base = declarative_base()


def get_engine():
    """Khởi tạo và trả về SQLAlchemy Engine kết nối CSDL."""
    return create_engine(DATABASE_URL, pool_pre_ping=True)


SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=get_engine())


def get_db():
    """Dependency cung cấp db session cho FastAPI endpoint."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
