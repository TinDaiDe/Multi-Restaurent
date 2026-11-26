"""Map configuration, explicit address search and optional road-route preview."""

from fastapi import APIRouter, Depends, Query
from app.model.entities import User
from app.services.auth import current_user
from app.services.customer import validate_coordinates
from app.services.maps import MapsService

router = APIRouter(prefix="/api/v1/common/maps", tags=["Maps"])


@router.get("/config")
def maps_config():
    return MapsService.config()


@router.get("/search")
def search_places(
    q: str = Query(min_length=3, max_length=200),
    latitude: float | None = Query(None, ge=-90, le=90, allow_inf_nan=False),
    longitude: float | None = Query(None, ge=-180, le=180, allow_inf_nan=False),
    user: User = Depends(current_user),
):
    validate_coordinates(latitude, longitude)
    return MapsService.search(q, latitude, longitude)


@router.get("/reverse")
def reverse_place(
    latitude: float = Query(ge=-90, le=90, allow_inf_nan=False),
    longitude: float = Query(ge=-180, le=180, allow_inf_nan=False),
    user: User = Depends(current_user),
):
    return MapsService.reverse(latitude, longitude)


@router.get("/route")
def route_preview(
    from_latitude: float = Query(ge=-90, le=90, allow_inf_nan=False),
    from_longitude: float = Query(ge=-180, le=180, allow_inf_nan=False),
    to_latitude: float = Query(ge=-90, le=90, allow_inf_nan=False),
    to_longitude: float = Query(ge=-180, le=180, allow_inf_nan=False),
    user: User = Depends(current_user),
):
    return MapsService.route(from_latitude, from_longitude, to_latitude, to_longitude)
