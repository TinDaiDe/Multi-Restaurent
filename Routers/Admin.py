from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="public/templates")


@router.get("/admin/dashboard")
async def dashboard(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="admin/reports.html",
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
        name="admin/order_monitor.html",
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
        name="admin/fee_settings.html",
        context={},
    )


@router.get("/admin/audit-logs")
async def audit_logs(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="modals/modal_audit_log.html",
        context={},
    )