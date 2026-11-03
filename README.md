# Multi-Restaurant System (Hệ Thống Đặt Món Đa Nhà Hàng)

## Phân công nhiệm vụ nhóm
- 1 người thống kê số lượng trang web
- 1 người vẽ ERD
- 1 người vẽ class diagram
- 1 người vẽ giao diện

---

## Cấu trúc thư mục dự án (Project Directory Structure)
```text
Multi-Restaurent/
│
├── .gitignore               # Cấu hình bỏ qua các file rác, file sinh tự động, môi trường ảo
├── requirements.txt         # Danh sách các thư viện cần cài đặt (FastAPI, Uvicorn, Jinja2,...)
├── README.md                # Tài liệu hướng dẫn & mô tả dự án
├── mainsever.py             # Điểm khởi chạy ứng dụng FastAPI chính
│
├── Routers/                 # Định tuyến API / Web pages (APIRouter)
│   ├── __init__.py
│   └── Home.py              # Router cho trang chủ
│
├── app/                     # Mã nguồn nghiệp vụ theo kiến trúc MVC
│   ├── controller/          # Điều hướng xử lý logic nghiệp vụ
│   │   └── __init__.py
│   ├── model/               # Định nghĩa Schema / Thực thể cơ sở dữ liệu
│   │   └── __init__.py
│   └── view/                # Xử lý hiển thị giao diện (nếu có logic render phía server)
│       └── __init__.py
│
├── public/                  # Tài nguyên tĩnh và giao diện frontend
│   ├── css/                 # Chứa các file stylesheet CSS
│   ├── js/                  # Chứa các file JavaScript tương tác giao diện
│   └── templates/           # Chứa các template HTML (Jinja2)
│       └── index.html
│
└── Resource/                # Tài nguyên hệ thống, dữ liệu tĩnh hoặc assets
    └── __init__.py
```

## Hướng dẫn cài đặt và khởi chạy (How to run)

1. **Khởi tạo và kích hoạt môi trường ảo:**
   ```bash
   python -m venv .venv
   # Trên Windows PowerShell:
   .venv\Scripts\Activate.ps1
   ```

2. **Cài đặt các thư viện cần thiết:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Khởi chạy máy chủ phát triển:**
   ```bash
   uvicorn mainsever:app --reload
   ```
   Truy cập vào trình duyệt: `http://127.0.0.1:8000`
---

## Hướng dẫn thiết lập Cơ sở dữ liệu (PostgreSQL 15 + PostGIS)

Dự án sử dụng **Docker** để đồng bộ hóa môi trường cơ sở dữ liệu không gian địa lý (PostGIS) cho toàn bộ thành viên trong nhóm.

### Các bước cài đặt cho thành viên mới:
1. Đảm bảo máy tính của bạn đã cài đặt và bật ứng dụng **Docker Desktop** (hỗ trợ WSL 2 trên Windows).
2. Tại thư mục gốc của dự án, tạo một file tên là `.env` (dựa trên cấu hình mẫu bên dưới hoặc file `.env.example`).
3. Nội dung cấu hình file `.env`:
   ```env
   DB_HOST=localhost
   DB_PORT=5432
   DB_NAME=restaurant_db
   DB_USER=dev_user
   DB_PASSWORD=dev_password
   DATABASE_URL=postgresql://dev_user:dev_password@localhost:5432/restaurant_db