"""Catalog: products CRUD + name autocomplete."""
from __future__ import annotations
from typing import Annotated, List

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import Product

router = APIRouter(prefix="/catalog", tags=["catalog"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class ProductCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    category: str = Field(..., min_length=1)
    price: float = Field(..., gt=0)
    sku: str = Field(..., min_length=1, max_length=50)


class ProductUpdate(BaseModel):
    name: str | None = Field(None, min_length=1, max_length=255)
    category: str | None = None
    price: float | None = Field(None, gt=0)
    sku: str | None = Field(None, min_length=1, max_length=50)


class ProductResponse(BaseModel):
    id: int
    name: str
    category: str
    price: float
    sku: str
    in_stock: bool = True
    class Config:
        from_attributes = True


class ProductListResponse(BaseModel):
    items: List[ProductResponse]
    total: int
    skip: int
    limit: int


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/products", response_model=ProductListResponse)
async def list_products(
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    session: AsyncSession = Depends(get_session),
) -> ProductListResponse:
    products = (await session.execute(
        select(Product).where(Product.is_deleted == False).order_by(Product.created_at.desc()).offset(skip).limit(limit)
    )).scalars().all()
    total = (await session.execute(select(func.count(Product.id)).where(Product.is_deleted == False))).scalar() or 0
    return ProductListResponse(items=[ProductResponse(**p.to_dict()) for p in products], total=total, skip=skip, limit=limit)


@router.get("/products/autocomplete")
async def autocomplete_products(
    query: Annotated[str, Query(min_length=1)],
    limit: Annotated[int, Query(ge=1, le=50)] = 10,
    session: AsyncSession = Depends(get_session),
) -> list[dict]:
    products = (await session.execute(
        select(Product).where(Product.name.ilike(f"{query}%"), Product.is_deleted == False).limit(limit)
    )).scalars().all()
    return [{"product_id": p.id, "name": p.name} for p in products]


@router.get("/products/{product_id}", response_model=ProductResponse)
async def get_product(product_id: int, session: AsyncSession = Depends(get_session)) -> ProductResponse:
    product = (await session.execute(
        select(Product).where(Product.id == product_id, Product.is_deleted == False)
    )).scalar_one_or_none()
    if not product:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    return ProductResponse(**product.to_dict())


@router.post("/products", response_model=ProductResponse, status_code=status.HTTP_201_CREATED)
async def create_product(data: ProductCreate, session: AsyncSession = Depends(get_session)) -> ProductResponse:
    product = Product(name=data.name, category=data.category, price=data.price, sku=data.sku, in_stock=True)
    session.add(product)
    await session.flush()
    return ProductResponse(**product.to_dict())


@router.patch("/products/{product_id}", response_model=ProductResponse)
async def update_product(
    product_id: int, data: ProductUpdate, session: AsyncSession = Depends(get_session)
) -> ProductResponse:
    if not (await session.execute(select(Product).where(Product.id == product_id, Product.is_deleted == False))).scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    updates = data.model_dump(exclude_unset=True)
    await session.execute(update(Product).where(Product.id == product_id).values(**updates))
    await session.flush()
    product = (await session.execute(select(Product).where(Product.id == product_id))).scalar_one()
    return ProductResponse(**product.to_dict())


@router.delete("/products/{product_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_product(product_id: int, session: AsyncSession = Depends(get_session)) -> None:
    if not (await session.execute(select(Product).where(Product.id == product_id, Product.is_deleted == False))).scalar_one_or_none():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Product not found")
    await session.execute(update(Product).where(Product.id == product_id).values(is_deleted=True))
    await session.flush()
