"""Warehouse: stock list, batch receive, FEFO reservation."""
from __future__ import annotations
from datetime import datetime
from typing import Annotated, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import Batch, Product, Reservation, Stock

router = APIRouter(prefix="/warehouse", tags=["warehouse"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class StockResponse(BaseModel):
    product_id: int
    product_name: str
    available: float
    reserved: float
    total: float
    expiry_date: datetime
    cell_location: str
    batch_id: int


class StockListResponse(BaseModel):
    items: List[StockResponse]
    total: int
    skip: int
    limit: int


class ReserveRequest(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    order_id: int = Field(..., gt=0)


class ReserveResponse(BaseModel):
    reservation_id: int
    product_id: int
    reserved_qty: int
    batch_id: int
    expiry_date: datetime
    status: str = "active"


class ReleaseRequest(BaseModel):
    reservation_id: int = Field(..., gt=0)


class ReceiveRequest(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity: int = Field(..., gt=0)
    expiry_date: datetime
    cell_location: str = Field(..., min_length=1)
    batch_reference: str = Field(..., min_length=1)


class ReceiveBatchResponse(BaseModel):
    batch_id: int
    product_id: int
    quantity_received: int
    status: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=StockListResponse)
async def list_stock(
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    session: AsyncSession = Depends(get_session),
) -> StockListResponse:
    stocks = (await session.execute(
        select(Stock).order_by(Stock.expiry_date.asc()).offset(skip).limit(limit)
    )).scalars().all()
    total = (await session.execute(select(func.count(Stock.id)))).scalar() or 0
    return StockListResponse(items=[StockResponse(**s.to_dict()) for s in stocks],
                             total=total, skip=skip, limit=limit)


@router.post("/reserve", response_model=ReserveResponse, status_code=status.HTTP_201_CREATED)
async def reserve_stock(data: ReserveRequest, session: AsyncSession = Depends(get_session)) -> ReserveResponse:
    # FEFO: pick the batch expiring soonest that has enough stock
    stock = (await session.execute(
        select(Stock).where(Stock.product_id == data.product_id, Stock.quantity_available >= data.quantity)
        .order_by(Stock.expiry_date.asc()).limit(1)
    )).scalar_one_or_none()
    if not stock:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Insufficient stock to reserve")

    reservation = Reservation(stock_id=stock.id, order_id=data.order_id,
                               product_id=data.product_id, quantity=data.quantity, status="active")
    session.add(reservation)
    await session.execute(
        update(Stock).where(Stock.id == stock.id).values(
            quantity_available=Stock.quantity_available - data.quantity,
            quantity_reserved=Stock.quantity_reserved + data.quantity,
        )
    )
    await session.flush()
    return ReserveResponse(reservation_id=reservation.id, product_id=data.product_id,
                           reserved_qty=data.quantity, batch_id=stock.batch_id,
                           expiry_date=stock.expiry_date)


@router.post("/release", status_code=status.HTTP_200_OK)
async def release_stock(data: ReleaseRequest, session: AsyncSession = Depends(get_session)) -> dict:
    reservation = (await session.execute(
        select(Reservation).where(Reservation.id == data.reservation_id)
    )).scalar_one_or_none()
    if not reservation:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Reservation not found")
    await session.execute(
        update(Stock).where(Stock.id == reservation.stock_id).values(
            quantity_available=Stock.quantity_available + reservation.quantity,
            quantity_reserved=Stock.quantity_reserved - reservation.quantity,
        )
    )
    await session.execute(update(Reservation).where(Reservation.id == data.reservation_id).values(status="released"))
    await session.flush()
    return {"status": "released"}


@router.post("/receive", response_model=ReceiveBatchResponse, status_code=status.HTTP_201_CREATED)
async def receive_batch(data: ReceiveRequest, session: AsyncSession = Depends(get_session)) -> ReceiveBatchResponse:
    product = (await session.execute(
        select(Product).where(Product.id == data.product_id, Product.is_deleted == False)
    )).scalar_one_or_none()
    if not product:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Product {data.product_id} not found")

    batch = Batch(product_id=data.product_id, quantity_received=data.quantity,
                  unit_type="unit", expiry_date=data.expiry_date,
                  batch_reference=data.batch_reference, status="in_stock")
    session.add(batch)
    await session.flush()

    session.add(Stock(batch_id=batch.id, product_id=data.product_id, product_name=product.name,
                      quantity_available=data.quantity, quantity_reserved=0,
                      unit_type="unit", cell_location=data.cell_location,
                      expiry_date=data.expiry_date, batch_reference=data.batch_reference))
    await session.flush()
    return ReceiveBatchResponse(batch_id=batch.id, product_id=data.product_id,
                                quantity_received=data.quantity, status="in_stock")
