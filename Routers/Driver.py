from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="public/templates")


@router.get("/driver/order-board")
async def order_board(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/order-board.html",
        context={},
    )


@router.get("/driver/delivery-active")
async def delivery_active(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/delivery-active.html",
        context={},
    )


@router.get("/driver/earnings")
async def earnings(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/earnings.html",
        context={},
    )