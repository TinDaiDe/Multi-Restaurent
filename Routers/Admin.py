from fastapi import APIRouter, Request
from app.templates import templates

router = APIRouter()


@router.get("/admin/dashboard")
async def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/dashboard.html",
        context={},
    )


@router.get("/admin/users")
async def users(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/users.html",
        context={},
    )


@router.get("/admin/orders-monitor")
async def orders_monitor(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/orders_monitor.html",
        context={},
    )


@router.get("/admin/dispatch-monitor")
async def dispatch_monitor(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/dispatch_monitor.html",
        context={},
    )


@router.get("/admin/billing-config")
async def billing_config(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/billing_config.html",
        context={},
    )


@router.get("/admin/audit-logs")
async def audit_logs(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/audit_logs.html",
        context={},
    )
