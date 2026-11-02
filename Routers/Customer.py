from fastapi import APIRouter, Request
from fastapi.templating import Jinja2Templates

router = APIRouter()
templates = Jinja2Templates(directory="public/templates")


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
        name="components/cart_drawer.html",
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
