from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="public/templates")


@router.get("/restaurant/orders")
async def orders(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/orders_board.html",
        context={},
    )


@router.get("/restaurant/menu")
async def menu(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/menu.html",
        context={},
    )


@router.get("/restaurant/store-info")
async def store_info(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/store_info.html",
        context={},
    )


@router.get("/restaurant/revenue")
async def revenue(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="restaurant/revenue.html",
        context={},
    )