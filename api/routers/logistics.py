"""Logistics: routes, delivery points, order assignments."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import Route, RouteAssignment, RoutePoint, User

router = APIRouter(prefix="/logistics", tags=["logistics"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class RoutePointCreate(BaseModel):
    client_id: int = Field(..., gt=0)
    address: str = Field(..., min_length=1, max_length=500)


class PlanRouteRequest(BaseModel):
    vehicle_id: int = Field(..., gt=0)
    driver_id: int = Field(..., gt=0)
    driver_name: str = Field(..., min_length=1, max_length=255)
    start_time: datetime
    points: List[RoutePointCreate] = Field(..., min_length=1)


class RouteResponse(BaseModel):
    id: int
    vehicle_id: int
    driver_name: str
    status: str
    points_count: int
    total_weight: float = 0.0
    total_volume: float = 0.0
    created_at: datetime


class RouteListResponse(BaseModel):
    items: List[RouteResponse]
    total: int
    skip: int
    limit: int


class AssignOrderRequest(BaseModel):
    order_id: int = Field(..., gt=0)
    point_index: int = Field(..., ge=0)


class UpdatePointStatusRequest(BaseModel):
    status: str
    notes: Optional[str] = Field(None, max_length=500)


class UpdatePointStatusResponse(BaseModel):
    point_id: int
    status: str
    updated_at: datetime


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=RouteListResponse)
async def list_routes(
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    route_status: Annotated[str | None, Query(alias="status")] = None,
    session: AsyncSession = Depends(get_session),
) -> RouteListResponse:
    stmt = select(Route).order_by(Route.created_at.desc())
    count_stmt = select(func.count(Route.id))
    if route_status:
        stmt = stmt.where(Route.status == route_status)
        count_stmt = count_stmt.where(Route.status == route_status)
    routes = (await session.execute(stmt.offset(skip).limit(limit))).scalars().all()
    total = (await session.execute(count_stmt)).scalar() or 0

    if not routes:
        return RouteListResponse(items=[], total=total, skip=skip, limit=limit)

    route_ids = [r.id for r in routes]
    cnt_res = (await session.execute(
        select(RoutePoint.route_id, func.count(RoutePoint.id))
        .where(RoutePoint.route_id.in_(route_ids))
        .group_by(RoutePoint.route_id)
    )).all()
    counts = {row[0]: int(row[1]) for row in cnt_res}

    return RouteListResponse(
        items=[RouteResponse(**r.to_dict(), points_count=counts.get(r.id, 0)) for r in routes],
        total=total, skip=skip, limit=limit,
    )


@router.post("", response_model=RouteResponse, status_code=status.HTTP_201_CREATED)
async def create_route(data: PlanRouteRequest, session: AsyncSession = Depends(get_session)) -> RouteResponse:
    user = (await session.execute(select(User).where(User.id == data.driver_id, User.is_active == True))).scalar_one_or_none()
    driver_name = user.username if user else data.driver_name

    route = Route(vehicle_id=data.vehicle_id, driver_id=data.driver_id, driver_name=driver_name,
                  status="planning", start_time=data.start_time)
    session.add(route)
    await session.flush()

    for idx, point in enumerate(data.points):
        session.add(RoutePoint(route_id=route.id, client_id=point.client_id,
                               address=point.address, sequence=idx + 1, status="pending"))
    await session.flush()
    return RouteResponse(**route.to_dict(), points_count=len(data.points))


@router.post("/{route_id}/assign", status_code=status.HTTP_200_OK)
async def assign_order(
    route_id: Annotated[int, Path(gt=0)],
    data: AssignOrderRequest,
    session: AsyncSession = Depends(get_session),
) -> dict:
    route_point = (await session.execute(
        select(RoutePoint).where(RoutePoint.route_id == route_id)
        .order_by(RoutePoint.sequence).offset(data.point_index).limit(1)
    )).scalar_one_or_none()
    if not route_point:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Route point not found at given index")

    session.add(RouteAssignment(route_id=route_id, route_point_id=route_point.id,
                                order_id=data.order_id, status="assigned"))
    await session.flush()
    return {"route_id": route_id, "point_id": route_point.id, "order_id": data.order_id, "status": "assigned"}


@router.patch("/points/{point_id}/status", response_model=UpdatePointStatusResponse)
async def update_point_status(
    point_id: Annotated[int, Path(gt=0)],
    data: UpdatePointStatusRequest,
    session: AsyncSession = Depends(get_session),
) -> UpdatePointStatusResponse:
    if not (await session.execute(select(RoutePoint).where(RoutePoint.id == point_id))).scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Route point not found")

    updates: dict = {"status": data.status}
    if data.notes:
        updates["notes"] = data.notes
    if data.status == "delivered":
        updates["completed_at"] = datetime.now(timezone.utc)

    await session.execute(update(RoutePoint).where(RoutePoint.id == point_id).values(**updates))
    await session.flush()
    return UpdatePointStatusResponse(point_id=point_id, status=data.status, updated_at=datetime.now(timezone.utc))
