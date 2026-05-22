"""Orders: create, list, get detail, update status."""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import Annotated, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import Order, OrderItem, OrderStatusHistory, Product, User

router = APIRouter(prefix="/orders", tags=["orders"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class OrderItemSchema(BaseModel):
    product_id: int
    product_name: str
    quantity: float
    unit_price: float
    total: float


class OrderSummary(BaseModel):
    id: int
    client_id: int
    client_name: str
    total_amount: float
    status: str
    delivery_date: datetime
    route_id: Optional[int] = None
    created_at: datetime


class OrderResponse(BaseModel):
    id: int
    client_id: int
    client_name: str
    items: List[OrderItemSchema]
    total_amount: float
    status: str
    delivery_date: datetime
    route_id: Optional[int] = None
    created_at: datetime


class OrderListResponse(BaseModel):
    items: List[OrderSummary]
    total: int
    skip: int
    limit: int


class CreateOrderItemRequest(BaseModel):
    product_id: int = Field(..., gt=0)
    quantity: float = Field(..., gt=0)


class CreateOrderRequest(BaseModel):
    client_id: int = Field(..., gt=0)
    items: List[CreateOrderItemRequest] = Field(..., min_length=1)
    delivery_date: datetime
    notes: Optional[str] = Field(None, max_length=500)


class UpdateOrderStatusRequest(BaseModel):
    status: str


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("", response_model=OrderListResponse)
async def list_orders(
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    created_from: Annotated[datetime | None, Query()] = None,
    created_to: Annotated[datetime | None, Query()] = None,
    session: AsyncSession = Depends(get_session),
) -> OrderListResponse:
    stmt = select(Order).order_by(Order.created_at.desc())
    count_stmt = select(func.count(Order.id))
    if created_from:
        stmt = stmt.where(Order.created_at >= created_from)
        count_stmt = count_stmt.where(Order.created_at >= created_from)
    if created_to:
        stmt = stmt.where(Order.created_at < created_to)
        count_stmt = count_stmt.where(Order.created_at < created_to)
    orders = (await session.execute(stmt.offset(skip).limit(limit))).scalars().all()
    total = (await session.execute(count_stmt)).scalar() or 0
    return OrderListResponse(items=[OrderSummary(**o.to_dict()) for o in orders], total=total, skip=skip, limit=limit)


@router.get("/{order_id}", response_model=OrderResponse)
async def get_order(order_id: int, session: AsyncSession = Depends(get_session)) -> OrderResponse:
    order = (await session.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if not order:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    items = (await session.execute(select(OrderItem).where(OrderItem.order_id == order_id))).scalars().all()
    return OrderResponse(**order.to_dict(), items=[
        {"product_id": i.product_id, "product_name": i.product_name,
         "quantity": i.quantity, "unit_price": float(i.unit_price), "total": float(i.total)}
        for i in items
    ])


@router.post("", response_model=OrderResponse, status_code=status.HTTP_201_CREATED)
async def create_order(data: CreateOrderRequest, session: AsyncSession = Depends(get_session)) -> OrderResponse:
    resolved: list[tuple[Decimal, str]] = []
    for item_req in data.items:
        product = (await session.execute(
            select(Product).where(Product.id == item_req.product_id, Product.is_deleted == False)
        )).scalar_one_or_none()
        if not product:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Product {item_req.product_id} not found")
        resolved.append((Decimal(str(product.price)), product.name))

    user = (await session.execute(select(User).where(User.id == data.client_id))).scalar_one_or_none()
    client_name = user.username if user else f"Client #{data.client_id}"

    total_amount = Decimal("0")
    items_data = []
    for item_req, (unit_price, product_name) in zip(data.items, resolved):
        item_total = Decimal(str(item_req.quantity)) * unit_price
        total_amount += item_total
        items_data.append((item_req, unit_price, item_total, product_name))

    order = Order(client_id=data.client_id, client_name=client_name,
                  total_amount=total_amount, status="draft",
                  delivery_date=data.delivery_date, notes=data.notes)
    session.add(order)
    await session.flush()

    for item_req, unit_price, item_total, product_name in items_data:
        session.add(OrderItem(
            order_id=order.id, product_id=item_req.product_id, product_name=product_name,
            quantity=item_req.quantity, unit_price=unit_price, total=item_total, status="pending",
        ))
    await session.flush()

    return OrderResponse(**order.to_dict(), items=[
        {"product_id": r.product_id, "product_name": pname,
         "quantity": r.quantity, "unit_price": float(up), "total": float(t)}
        for r, up, t, pname in items_data
    ])


@router.patch("/{order_id}/status", response_model=OrderSummary)
async def update_order_status(
    order_id: int, data: UpdateOrderStatusRequest, session: AsyncSession = Depends(get_session)
) -> OrderSummary:
    order = (await session.execute(select(Order).where(Order.id == order_id))).scalar_one_or_none()
    if not order:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Order not found")
    session.add(OrderStatusHistory(order_id=order_id, old_status=order.status, new_status=data.status, changed_by="system"))
    await session.execute(update(Order).where(Order.id == order_id).values(status=data.status))
    await session.flush()
    updated = (await session.execute(select(Order).where(Order.id == order_id))).scalar_one()
    return OrderSummary(**updated.to_dict())
