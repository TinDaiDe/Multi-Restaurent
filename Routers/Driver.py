from pathlib import Path
from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "public" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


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
