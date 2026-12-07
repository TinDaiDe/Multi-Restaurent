"""Dedicated HTML pages for Login, Password Reset, Security, and 3 Role-Specific Registration flows."""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.model.database import get_db
from app.model.entities import User, UserRole, UserStatus
from app.services import auth
from app.templates import templates

router = APIRouter()

ROLE_HOME = {
    UserRole.CUSTOMER: "/",
    UserRole.RESTAURANT_MANAGER: "/restaurant/orders",
    UserRole.DRIVER: "/driver/order-board",
    UserRole.ADMIN: "/admin/dashboard",
}

NO_STORE_HEADERS = {
    "Cache-Control": "no-store, no-cache, must-revalidate, max-age=0",
    "Pragma": "no-cache",
    "Expires": "0",
}


def _redirect_if_authenticated(
    request: Request, db: Session
) -> RedirectResponse | None:
    token = request.cookies.get("access_token")
    if not token:
        return None
    try:
        payload = auth.decode_signed_token(
            token, allowed_purposes={"customer-api-v1"}
        )
        if auth.is_token_revoked(db, payload["_jti"]):
            return None
        user = db.get(User, payload["sub"])
        if user is None or user.status != UserStatus.ACTIVE:
            return None
        if "sv" in payload and payload["sv"] != (user.session_version or 0):
            return None
        target = ROLE_HOME.get(user.role, "/")
        return RedirectResponse(url=target, status_code=302, headers=NO_STORE_HEADERS)
    except Exception:
        return None


def _render_guest_page(request: Request, db: Session, template_name: str):
    redirect = _redirect_if_authenticated(request, db)
    if redirect is not None:
        return redirect
    return templates.TemplateResponse(
        request=request,
        name=template_name,
        context={},
        headers=NO_STORE_HEADERS,
    )


@router.get("/login")
async def login_page(request: Request, db: Session = Depends(get_db)):
    return _render_guest_page(request, db, "auth/login.html")


@router.get("/forgot-password")
async def forgot_password_page(request: Request, db: Session = Depends(get_db)):
    return _render_guest_page(request, db, "auth/forgot_password.html")


@router.get("/register/customer")
async def register_customer_page(request: Request, db: Session = Depends(get_db)):
    return _render_guest_page(request, db, "auth/register_customer.html")


@router.get("/register/driver")
async def register_driver_page(request: Request, db: Session = Depends(get_db)):
    return _render_guest_page(request, db, "auth/register_driver.html")


@router.get("/register/restaurant")
@router.get("/register/merchant")
async def register_restaurant_page(request: Request, db: Session = Depends(get_db)):
    return _render_guest_page(request, db, "auth/register_restaurant.html")


@router.get("/account/security")
async def account_security_page(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="auth/security.html",
        context={},
        headers=NO_STORE_HEADERS,
    )
