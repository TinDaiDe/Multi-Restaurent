"""Comprehensive tests for Phone+Password Login, OTP Sandbox, 3-Role Registration, KYC Uploads, and Admin Onboarding."""

from __future__ import annotations

from contextlib import contextmanager
from datetime import timedelta
from io import BytesIO
import re

from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy import BigInteger, String, create_engine, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.compiler import compiles
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.model.customer import CartItem, Voucher  # noqa: F401
from app.model.database import Base, get_db
from app.model.entities import (
    Driver,
    Order,
    Restaurant,
    User,
    UserRole,
    UserStatus,
    utcnow,
)
from app.model.operations import (
    AuditLog,  # noqa: F401
    FeeSettings,
    OtpVerification,
    SystemConfig,
    VerificationDocument,
)
from app.services.auth import hash_password, issue_token
from mainsever import app


def _make_png_bytes(width: int = 24, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color=(20, 99, 69)).save(buf, format="PNG")
    return buf.getvalue()


def _make_transparent_png_bytes(width: int = 24, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGBA", (width, height), color=(20, 99, 69, 128)).save(buf, format="PNG")
    return buf.getvalue()


def _make_webp_bytes(width: int = 24, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color=(20, 99, 69)).save(buf, format="WEBP")
    return buf.getvalue()


def _make_jpeg_bytes(width: int = 24, height: int = 24) -> bytes:
    buf = BytesIO()
    Image.new("RGB", (width, height), color=(244, 198, 84)).save(buf, format="JPEG")
    return buf.getvalue()


def _make_pdf_bytes() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


def _make_interactive_pdf_bytes() -> bytes:
    from pypdf import PdfWriter

    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.add_js("app.alert('xss');")
    buf = BytesIO()
    writer.write(buf)
    return buf.getvalue()


@contextmanager
def auth_kyc_harness(monkeypatch, tmp_path, *, sandbox_mode: str = "true"):
    @compiles(JSONB, "sqlite")
    def _compile_jsonb_sqlite(_element, _compiler, **_kw):
        return "JSON"

    @compiles(BigInteger, "sqlite")
    def _compile_bigint_sqlite(_element, _compiler, **_kw):
        return "INTEGER"

    monkeypatch.setenv("AUTH_SECRET", "auth-kyc-test-secret-minimum-32-chars")
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("KYC_UPLOAD_DIR", str(tmp_path / "kyc_uploads"))
    monkeypatch.setenv("OTP_SANDBOX_MODE", sandbox_mode)

    saved_cols = []
    for model_cls, col_name in (
        (Restaurant, "geom"),
        (Driver, "geom"),
        (Order, "delivery_geom"),
    ):
        col = model_cls.__table__.c[col_name]
        saved_cols.append((col, col.type, col.computed))
        col.type = String()
        col.computed = None

    sqlite_engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    try:
        Base.metadata.create_all(bind=sqlite_engine)
        SessionTesting = sessionmaker(
            autocommit=False, autoflush=False, bind=sqlite_engine
        )
        with SessionTesting() as db:
            db.add(FeeSettings(id=1))
            db.add_all(
                [
                    SystemConfig(
                        key="MAX_LOGIN_ATTEMPTS",
                        value="5",
                        unit="lần",
                        description="Max failed logins",
                    ),
                    SystemConfig(
                        key="LOGIN_LOCKOUT_MINUTES",
                        value="15",
                        unit="phút",
                        description="Lockout minutes",
                    ),
                ]
            )
            admin = User(
                full_name="Quản trị viên KYC",
                email="admin_kyc@labep.vn",
                phone="0900000099",
                password_hash=hash_password("Pass1234!"),
                role=UserRole.ADMIN,
                status=UserStatus.ACTIVE,
                is_verified=True,
            )
            db.add(admin)
            db.commit()
            admin_id = admin.id

        def override_get_db():
            with SessionTesting() as db:
                yield db

        app.dependency_overrides[get_db] = override_get_db
        with TestClient(app) as client:
            yield client, SessionTesting, admin_id
    finally:
        app.dependency_overrides.clear()
        for col, col_type, comp in saved_cols:
            col.type = col_type
            col.computed = comp
        sqlite_engine.dispose()


def test_html_auth_and_admin_onboarding_pages_return_200(monkeypatch, tmp_path):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, _, _):
        for route in (
            "/login",
            "/forgot-password",
            "/account/security",
            "/register/customer",
            "/register/driver",
            "/register/restaurant",
            "/register/merchant",
            "/admin/verifications",
            "/admin/partners/create-offline",
        ):
            resp = client.get(route)
            assert resp.status_code == 200, f"Route {route} failed: {resp.status_code}"

        # Unauthenticated /login must return Cache-Control: no-store
        login_page = client.get("/login")
        assert "no-store" in login_page.headers.get("cache-control", "")

        # Authenticated /login must redirect 302 to role portal (prevent Back-to-login)
        drv_token = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0900000099", "password": "Pass1234!"},
        ).json()["access_token"]
        redir = client.get(
            "/login",
            cookies={"access_token": drv_token},
            follow_redirects=False,
        )
        assert redir.status_code == 302
        assert redir.headers["location"] == "/admin/dashboard"


def test_customer_registration_without_email_otp_sandbox_and_phone_login(
    monkeypatch, tmp_path
):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, SessionTesting, _):
        reg = client.post(
            "/api/v1/auth/register/customer",
            json={
                "full_name": "Nguyễn Thị Mai",
                "phone_number": "0912000111",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert reg.status_code == 201, reg.text
        reg_data = reg.json()
        assert reg_data["user"]["email"] is None
        assert reg_data["user"]["status"] == "UNVERIFIED"
        assert reg_data["otp"]["sandbox_mode"] is True
        sandbox_otp = reg_data["otp"]["sandbox_otp"]
        assert len(sandbox_otp) == 6

        # Unverified account login returns 403 VERIFY_OTP
        blocked = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000111", "password": "Password123!"},
        )
        assert blocked.status_code == 403
        assert blocked.json()["detail"]["account_status"] == "UNVERIFIED"
        assert blocked.json()["detail"]["next_action"] == "VERIFY_OTP"

        # Verify using sandbox fallback 123456
        verify = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000111",
                "otp_code": "123456",
                "purpose": "REGISTER",
            },
        )
        assert verify.status_code == 200, verify.text
        vdata = verify.json()
        assert vdata["verified"] is True
        assert vdata["next_step"] == "ACTIVE"
        assert vdata["user"]["status"] == "ACTIVE"
        assert vdata["access_token"]

        # Single-use invalidation: reusing OTP fails
        reuse = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000111",
                "otp_code": sandbox_otp,
                "purpose": "REGISTER",
            },
        )
        assert reuse.status_code == 400

        # Both /api/v1/auth/login and /login alias work with phone_number + password
        login_v1 = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000111", "password": "Password123!"},
        )
        assert login_v1.status_code == 200
        assert login_v1.json()["user"]["phone"] == "0912000111"

        login_alias = client.post(
            "/login",
            json={"phone_number": "0912000111", "password": "Password123!"},
        )
        assert login_alias.status_code == 200
        assert login_alias.json()["access_token"]

        with SessionTesting() as db:
            user = db.scalar(select(User).where(User.phone == "0912000111"))
            assert user is not None
            assert user.status == UserStatus.ACTIVE


def test_otp_expiry_max_attempts_cooldown_and_forgot_password(monkeypatch, tmp_path):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, SessionTesting, _):
        # Seed active user first
        with SessionTesting() as db:
            db.add(
                User(
                    full_name="Trần Hoàng Long",
                    email=None,
                    phone="0912000222",
                    password_hash=hash_password("OldPass123!"),
                    role=UserRole.CUSTOMER,
                    status=UserStatus.ACTIVE,
                    is_verified=True,
                )
            )
            db.commit()

        # Unknown phone cannot send RESET_PASSWORD
        unknown = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "0999888777", "purpose": "RESET_PASSWORD"},
        )
        assert unknown.status_code == 404

        # Step 1: send RESET_PASSWORD OTP
        sent = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "0912000222", "purpose": "RESET_PASSWORD"},
        )
        assert sent.status_code == 200
        code1 = sent.json()["sandbox_otp"]

        # Immediate resend hits 30s cooldown (429)
        cooldown = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "0912000222", "purpose": "RESET_PASSWORD"},
        )
        assert cooldown.status_code == 429

        # Max 5 attempts lockout
        for i in range(4):
            bad = client.post(
                "/api/v1/auth/verify-otp",
                json={
                    "phone_number": "0912000222",
                    "otp_code": "000000",
                    "purpose": "RESET_PASSWORD",
                },
            )
            assert bad.status_code == 400, f"Attempt {i+1}: {bad.text}"

        fifth = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000222",
                "otp_code": "000000",
                "purpose": "RESET_PASSWORD",
            },
        )
        assert fifth.status_code == 429

        # Force back created_at so we can request a fresh OTP, then expire it
        with SessionTesting() as db:
            rec = db.scalar(
                select(OtpVerification)
                .where(OtpVerification.phone_number == "0912000222")
                .order_by(OtpVerification.otp_id.desc())
            )
            assert rec is not None and rec.is_used is True

        # Issue another OTP with timestamp aged >30s
        with SessionTesting() as db:
            db.add(
                OtpVerification(
                    phone_number="0912000222",
                    otp_code="654321",
                    purpose="RESET_PASSWORD",
                    expires_at=utcnow() - timedelta(seconds=10),
                    is_used=False,
                    attempt_count=0,
                )
            )
            db.commit()

        expired = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000222",
                "otp_code": "654321",
                "purpose": "RESET_PASSWORD",
            },
        )
        assert expired.status_code == 400
        assert "hết hạn" in expired.json()["detail"].lower()

        # Issue valid OTP and complete password reset
        with SessionTesting() as db:
            db.add(
                OtpVerification(
                    phone_number="0912000222",
                    otp_code="246810",
                    purpose="RESET_PASSWORD",
                    expires_at=utcnow() + timedelta(minutes=5),
                    is_used=False,
                    attempt_count=0,
                )
            )
            db.commit()

        ok_verify = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000222",
                "otp_code": "246810",
                "purpose": "RESET_PASSWORD",
            },
        )
        assert ok_verify.status_code == 200
        reset_token = ok_verify.json()["reset_token"]
        assert reset_token

        reset_resp = client.post(
            "/api/v1/auth/forgot-password/reset",
            json={
                "reset_token": reset_token,
                "new_password": "NewPass456!",
                "confirm_password": "NewPass456!",
            },
        )
        assert reset_resp.status_code == 200

        assert (
            client.post(
                "/api/v1/auth/login",
                json={"phone_number": "0912000222", "password": "OldPass123!"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"phone_number": "0912000222", "password": "NewPass456!"},
            ).status_code
            == 200
        )


def test_driver_kyc_upload_validation_reject_resubmit_and_approve(monkeypatch, tmp_path):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, SessionTesting, admin_id):
        # Step 1: Register driver
        reg = client.post(
            "/api/v1/auth/register/driver",
            json={
                "full_name": "Lê Văn Tài",
                "phone_number": "0912000333",
                "password": "Password123!",
                "confirm_password": "Password123!",
                "vehicle_type": "MOTORBIKE",
                "license_plate": "59P2-123.45",
            },
        )
        assert reg.status_code == 201, reg.text
        otp_code = reg.json()["otp"]["sandbox_otp"]

        # Verify OTP -> returns onboarding_token & keeps account UNVERIFIED until KYC submit
        v_resp = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000333",
                "otp_code": otp_code,
                "purpose": "REGISTER",
            },
        )
        assert v_resp.status_code == 200
        onboarding_token = v_resp.json()["onboarding_token"]
        driver_id = v_resp.json()["user"]["id"]
        headers = {"Authorization": f"Bearer {onboarding_token}"}

        # Security validation: disallowed extension, corrupt image, >5MB PDF
        bad_ext = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "CCCD_FRONT"},
            files={"file": ("malware.exe", b"MZ\x90\x00", "application/octet-stream")},
        )
        assert bad_ext.status_code == 422

        bad_img = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "CCCD_FRONT"},
            files={"file": ("fake.jpg", b"not-a-real-jpeg", "image/jpeg")},
        )
        assert bad_img.status_code == 422

        too_big = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "CCCD_FRONT"},
            files={
                "file": (
                    "huge.pdf",
                    b"%PDF-" + b"A" * (5 * 1024 * 1024 + 10),
                    "application/pdf",
                )
            },
        )
        assert too_big.status_code == 413

        # Upload only 2 of 3 docs -> submit fails with missing doc message
        u1 = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "CCCD_FRONT"},
            files={"file": ("front.png", _make_png_bytes(), "image/png")},
        )
        assert u1.status_code == 201, u1.text
        assert re.fullmatch(r"[a-f0-9]{32}\.png", u1.json()["file_path"])

        u2 = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "CCCD_BACK"},
            files={"file": ("back.jpg", _make_jpeg_bytes(), "image/jpeg")},
        )
        assert u2.status_code == 201, u2.text

        incomplete = client.post("/api/v1/auth/kyc/submit", headers=headers)
        assert incomplete.status_code == 422

        # Upload 3rd required doc (PDF) and submit -> PENDING_APPROVAL
        u3 = client.post(
            "/api/v1/auth/kyc/upload",
            headers=headers,
            data={"doc_type": "DRIVER_LICENSE"},
            files={"file": ("gplx.pdf", _make_pdf_bytes(), "application/pdf")},
        )
        assert u3.status_code == 201, u3.text
        gplx_doc_id = u3.json()["doc_id"]

        submitted = client.post("/api/v1/auth/kyc/submit", headers=headers)
        assert submitted.status_code == 200
        assert submitted.json()["account_status"] == "PENDING_APPROVAL"

        # Pending driver login returns 403 PENDING_APPROVAL
        pending_login = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000333", "password": "Password123!"},
        )
        assert pending_login.status_code == 403
        assert pending_login.json()["detail"]["account_status"] == "PENDING_APPROVAL"

        # Admin lists queue and previews private document
        admin_token = issue_token(admin_id)
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        queue = client.get(
            "/api/v1/admin/verifications?role=DRIVER&status=PENDING_APPROVAL",
            headers=admin_headers,
        )
        assert queue.status_code == 200
        assert any(item["user_id"] == driver_id for item in queue.json()["items"])

        doc_resp = client.get(
            f"/api/v1/admin/verifications/documents/{gplx_doc_id}",
            headers=admin_headers,
        )
        assert doc_resp.status_code == 200
        assert doc_resp.content.startswith(b"%PDF-")

        # Reject without valid reason fails 422
        assert (
            client.post(
                f"/api/v1/admin/verifications/{driver_id}/reject",
                headers=admin_headers,
                json={"reject_reason": "ab"},
            ).status_code
            == 422
        )

        # Reject with valid reason -> REJECTED
        rej = client.post(
            f"/api/v1/admin/verifications/{driver_id}/reject",
            headers=admin_headers,
            json={"reject_reason": "Ảnh GPLX bị mờ góc dưới"},
        )
        assert rej.status_code == 200
        assert rej.json()["status"] == "REJECTED"

        # Rejected login gets reason + resubmit_token
        rej_login = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000333", "password": "Password123!"},
        )
        assert rej_login.status_code == 403
        detail = rej_login.json()["detail"]
        assert detail["account_status"] == "REJECTED"
        assert "GPLX" in detail["reject_reason"]
        resubmit_headers = {"Authorization": f"Bearer {detail['resubmit_token']}"}

        # Submitting without uploading any replacement document fails with 422
        empty_resub = client.post("/api/v1/auth/kyc/submit", headers=resubmit_headers)
        assert empty_resub.status_code == 422

        # Re-upload replacement doc and resubmit -> PENDING_APPROVAL again
        re_up = client.post(
            "/api/v1/auth/kyc/upload",
            headers=resubmit_headers,
            data={"doc_type": "DRIVER_LICENSE"},
            files={"file": ("gplx-clear.png", _make_png_bytes(), "image/png")},
        )
        assert re_up.status_code == 201
        resub = client.post("/api/v1/auth/kyc/submit", headers=resubmit_headers)
        assert resub.status_code == 200
        assert resub.json()["account_status"] == "PENDING_APPROVAL"

        # Admin approves -> ACTIVE & all docs APPROVED -> login succeeds
        appr = client.post(
            f"/api/v1/admin/verifications/{driver_id}/approve",
            headers=admin_headers,
            json={"note": "Hồ sơ rõ nét"},
        )
        assert appr.status_code == 200
        assert appr.json()["status"] == "ACTIVE"
        assert all(d["review_status"] == "APPROVED" for d in appr.json()["documents"])

        ok_login = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000333", "password": "Password123!"},
        )
        assert ok_login.status_code == 200
        assert ok_login.json()["user"]["status"] == "ACTIVE"


def test_restaurant_kyc_and_admin_offline_partner_onboarding(monkeypatch, tmp_path):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, SessionTesting, admin_id):
        # Restaurant registration + OTP + 3 proof-of-existence docs
        reg = client.post(
            "/api/v1/auth/register/restaurant",
            json={
                "full_name": "Phạm Lan Anh",
                "restaurant_name": "Bếp Cô Ba Sài Gòn",
                "restaurant_address": "42 Pasteur, Quận 1, TP.HCM",
                "phone_number": "0912000444",
                "opening_time": "08:00",
                "closing_time": "22:00",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert reg.status_code == 201, reg.text
        v = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000444",
                "otp_code": "123456",
                "purpose": "REGISTER",
            },
        )
        assert v.status_code == 200
        tok = v.json()["onboarding_token"]
        rest_user_id = v.json()["user"]["id"]
        h = {"Authorization": f"Bearer {tok}"}

        for doc_type in ("BUSINESS_LICENSE", "FOOD_SAFETY_CERT", "STORE_PHOTO"):
            up = client.post(
                "/api/v1/auth/kyc/upload",
                headers=h,
                data={"doc_type": doc_type},
                files={"file": (f"{doc_type.lower()}.png", _make_png_bytes(), "image/png")},
            )
            assert up.status_code == 201, up.text

        sub = client.post("/api/v1/auth/kyc/submit", headers=h)
        assert sub.status_code == 200
        assert sub.json()["account_status"] == "PENDING_APPROVAL"

        # Offline partner creation by Admin (Driver + Restaurant)
        admin_token = issue_token(admin_id)
        admin_headers = {"Authorization": f"Bearer {admin_token}"}

        off_drv = client.post(
            "/api/v1/admin/partners/create-offline",
            headers=admin_headers,
            data={
                "role": "DRIVER",
                "full_name": "Nguyễn Quốc Toản",
                "phone_number": "0912000555",
                "password": "Password123!",
                "vehicle_type": "CAR",
                "license_plate": "51H-888.99",
            },
            files={
                "CCCD_FRONT": ("cccd.jpg", _make_jpeg_bytes(), "image/jpeg"),
            },
        )
        assert off_drv.status_code == 201, off_drv.text
        drv_json = off_drv.json()
        assert drv_json["status"] == "ACTIVE"
        assert drv_json["created_by_admin_id"] == admin_id
        assert drv_json["documents"][0]["review_status"] == "APPROVED"

        off_rest = client.post(
            "/api/v1/admin/partners/create-offline",
            headers=admin_headers,
            data={
                "role": "RESTAURANT",
                "full_name": "Vũ Hải Yến",
                "phone_number": "0912000666",
                "password": "Password123!",
                "restaurant_name": "Phở Gia Truyền 1990",
                "restaurant_address": "15 Hai Bà Trưng, Quận 1, TP.HCM",
                "opening_time": "06:00",
                "closing_time": "22:00",
            },
            files={
                "BUSINESS_LICENSE": ("gpkd.pdf", _make_pdf_bytes(), "application/pdf"),
            },
        )
        assert off_rest.status_code == 201, off_rest.text
        rest_json = off_rest.json()
        assert rest_json["status"] == "ACTIVE"
        assert rest_json["created_by_admin_id"] == admin_id
        assert rest_json["profile"]["restaurant_name"] == "Phở Gia Truyền 1990"

        # Both offline-created partners can login immediately without OTP
        for phone in ("0912000555", "0912000666"):
            login_resp = client.post(
                "/api/v1/auth/login",
                json={"phone_number": phone, "password": "Password123!"},
            )
            assert login_resp.status_code == 200

        # Non-admin customer token cannot access Admin verification endpoints
        cust_tok = login_resp = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000555", "password": "Password123!"},
        ).json()["access_token"]
        forbidden = client.get(
            f"/api/v1/admin/verifications?role=RESTAURANT",
            headers={"Authorization": f"Bearer {cust_tok}"},
        )
        assert forbidden.status_code == 403

        # Admin verifies the pending restaurant exists in queue
        q = client.get(
            "/api/v1/admin/verifications?role=RESTAURANT&status=PENDING_APPROVAL",
            headers=admin_headers,
        )
        assert q.status_code == 200
        assert any(item["user_id"] == rest_user_id for item in q.json()["items"])


def test_merged_security_phone_normalization_session_version_and_change_phone(
    monkeypatch, tmp_path
):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, _, _):
        # Register using +84 format with spaces -> canonical 0912000777
        reg = client.post(
            "/api/v1/auth/register/customer",
            json={
                "full_name": "Phạm Minh Tuấn",
                "phone_number": "+84 912 000 777",
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert reg.status_code == 201, reg.text
        assert reg.json()["user"]["phone"] == "0912000777"

        v = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "84912000777",
                "otp_code": "123456",
                "purpose": "REGISTER",
            },
        )
        assert v.status_code == 200
        assert v.json()["user"]["phone_verified"] is True

        # Login with +84 format and keep access + refresh tokens
        login1 = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "+84912000777", "password": "Password123!"},
        )
        assert login1.status_code == 200
        old_access = login1.json()["access_token"]
        old_refresh = login1.json()["refresh_token"]

        # Forgot-password reset increments session_version and revokes old tokens
        client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "+84 912 000 777", "purpose": "RESET_PASSWORD"},
        )
        vr = client.post(
            "/api/v1/auth/verify-otp",
            json={
                "phone_number": "0912000777",
                "otp_code": "123456",
                "purpose": "RESET_PASSWORD",
            },
        )
        reset = client.post(
            "/api/v1/auth/forgot-password/reset",
            json={
                "reset_token": vr.json()["reset_token"],
                "new_password": "NewPassword456!",
                "confirm_password": "NewPassword456!",
            },
        )
        assert reset.status_code == 200

        assert (
            client.get(
                "/api/v1/customer/profile",
                headers={"Authorization": f"Bearer {old_access}"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/refresh",
                json={"refresh_token": old_refresh},
            ).status_code
            == 401
        )

        # Log in with new password, then change phone via /api/v1/auth/change-phone
        login2 = client.post(
            "/api/v1/auth/login",
            json={"phone_number": "0912000777", "password": "NewPassword456!"},
        )
        assert login2.status_code == 200
        access2 = login2.json()["access_token"]

        # Send CHANGE_PHONE OTP to new normalized phone +84 912 000 888
        otp_chg = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "+84 912 000 888", "purpose": "CHANGE_PHONE"},
        )
        assert otp_chg.status_code == 200, otp_chg.text

        # Wrong current password rejected
        wrong_pw = client.post(
            "/api/v1/auth/change-phone",
            headers={"Authorization": f"Bearer {access2}"},
            json={
                "current_password": "WrongPassword!",
                "new_phone_number": "+84 912 000 888",
                "otp_code": otp_chg.json()["sandbox_otp"],
            },
        )
        assert wrong_pw.status_code == 401

        # Valid change phone rotates phone and invalidates access2
        chg = client.post(
            "/api/v1/auth/change-phone",
            headers={"Authorization": f"Bearer {access2}"},
            json={
                "current_password": "NewPassword456!",
                "new_phone_number": "+84 912 000 888",
                "otp_code": otp_chg.json()["sandbox_otp"],
            },
        )
        assert chg.status_code == 200, chg.text
        assert chg.json()["user"]["phone"] == "0912000888"
        new_access = chg.json()["access_token"]

        assert (
            client.get(
                "/api/v1/customer/profile",
                headers={"Authorization": f"Bearer {access2}"},
            ).status_code
            == 401
        )
        assert (
            client.get(
                "/api/v1/customer/profile",
                headers={"Authorization": f"Bearer {new_access}"},
            ).status_code
            == 200
        )


def test_merged_kyc_passive_pdf_webp_production_otp_and_hourly_quota(
    monkeypatch, tmp_path
):
    with auth_kyc_harness(monkeypatch, tmp_path) as (client, SessionTesting, admin_id):
        # Restaurant registration with explicit map coordinates
        reg = client.post(
            "/api/v1/auth/register/restaurant",
            json={
                "full_name": "Đặng Thảo Vy",
                "restaurant_name": "Bún Đậu Phố Cổ",
                "restaurant_address": "10 Lý Tự Trọng, Quận 1, TP.HCM",
                "phone_number": "0912000999",
                "latitude": 10.781234,
                "longitude": 106.701234,
                "password": "Password123!",
                "confirm_password": "Password123!",
            },
        )
        assert reg.status_code == 201, reg.text
        uid = reg.json()["user"]["id"]
        with SessionTesting() as db:
            rest = db.scalar(select(Restaurant).where(Restaurant.owner_id == uid))
            assert rest is not None
            assert round(float(rest.latitude), 6) == 10.781234
            assert round(float(rest.longitude), 6) == 106.701234

        v = client.post(
            "/api/v1/auth/verify-otp",
            json={"phone_number": "0912000999", "otp_code": "123456", "purpose": "REGISTER"},
        )
        h = {"Authorization": f"Bearer {v.json()['onboarding_token']}"}

        # Interactive PDF (/OpenAction /JS) must be rejected 422
        bad_pdf = client.post(
            "/api/v1/auth/kyc/upload",
            headers=h,
            data={"doc_type": "BUSINESS_LICENSE"},
            files={"file": ("js.pdf", _make_interactive_pdf_bytes(), "application/pdf")},
        )
        assert bad_pdf.status_code == 422

        # Valid passive PDF stores SHA-256 digest
        ok_pdf = client.post(
            "/api/v1/auth/kyc/upload",
            headers=h,
            data={"doc_type": "BUSINESS_LICENSE"},
            files={"file": ("gpkd.pdf", _make_pdf_bytes(), "application/pdf")},
        )
        assert ok_pdf.status_code == 201, ok_pdf.text
        assert len(ok_pdf.json()["digest"]) == 64
        pdf_doc_id = ok_pdf.json()["doc_id"]

        # WebP and transparent PNG accepted cleanly
        ok_webp = client.post(
            "/api/v1/auth/kyc/upload",
            headers=h,
            data={"doc_type": "FOOD_SAFETY_CERT"},
            files={"file": ("attp.webp", _make_webp_bytes(), "image/webp")},
        )
        assert ok_webp.status_code == 201, ok_webp.text

        ok_rgba = client.post(
            "/api/v1/auth/kyc/upload",
            headers=h,
            data={"doc_type": "STORE_PHOTO"},
            files={"file": ("store.png", _make_transparent_png_bytes(), "image/png")},
        )
        assert ok_rgba.status_code == 201, ok_rgba.text

        # Admin document download carries private CSP & no-store security headers
        admin_h = {"Authorization": f"Bearer {issue_token(admin_id)}"}
        dl = client.get(
            f"/api/v1/admin/verifications/documents/{pdf_doc_id}",
            headers=admin_h,
        )
        assert dl.status_code == 200
        assert dl.headers.get("content-security-policy") == "sandbox; default-src 'none'"
        assert "no-store" in dl.headers.get("cache-control", "")

        # Hourly phone limit (5/hour)
        with SessionTesting() as db:
            for idx in range(5):
                db.add(
                    OtpVerification(
                        phone_number="0912111222",
                        otp_code="111111",
                        purpose="REGISTER",
                        expires_at=utcnow() + timedelta(minutes=5),
                        is_used=True,
                        attempt_count=0,
                    )
                )
            db.commit()
        throttled = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "0912111222", "purpose": "REGISTER"},
        )
        assert throttled.status_code == 429

        # Production guard blocks OTP sandbox
        monkeypatch.setenv("APP_ENV", "production")
        monkeypatch.delenv("OTP_PROVIDER", raising=False)
        prod_blocked = client.post(
            "/api/v1/auth/send-otp",
            json={"phone_number": "0912111333", "purpose": "REGISTER"},
        )
        assert prod_blocked.status_code == 503
