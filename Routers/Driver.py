from fastapi import APIRouter, Request
from app.templates import templates

router = APIRouter()


@router.get("/driver/order-board")
async def order_board(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/order_board.html",
        context={},
    )


@router.get("/driver/delivery-active")
async def delivery_active(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/delivery_active.html",
        context={},
    )


@router.get("/driver/earnings")
async def earnings(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="driver/earnings.html",
        context={},
    )
