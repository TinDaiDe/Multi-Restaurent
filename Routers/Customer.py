from pathlib import Path
from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
TEMPLATES_DIR = Path(__file__).resolve().parent.parent / "public" / "templates"
templates = Jinja2Templates(directory=str(TEMPLATES_DIR))


@router.get("/")
async def home(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/home.html",
        context={},
    )


@router.get("/restaurant/{restaurant_id:int}")
async def restaurant_menu(request: Request, restaurant_id: int):
    return templates.TemplateResponse(
        request=request,
        name="customer/restaurant_menu.html",
        context={"restaurant_id": restaurant_id},
    )


@router.get("/cart")
async def cart(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/cart.html",
        context={},
    )


@router.get("/checkout")
async def checkout(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/checkout.html",
        context={},
    )


@router.get("/tracking/{order_id}")
async def tracking(request: Request, order_id: str):
    return templates.TemplateResponse(
        request=request,
        name="customer/tracking.html",
        context={"order_id": order_id},
    )


@router.get("/order-history")
async def order_history(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/order_history.html",
        context={},
    )


@router.get("/profile")
async def profile(request: Request):
    return templates.TemplateResponse(
        request=request,
        name="customer/profile.html",
        context={},
    )
