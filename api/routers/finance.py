"""Finance: transactions, balance, invoice generation."""
from __future__ import annotations
from datetime import datetime
from decimal import Decimal
from typing import Annotated, List

from fastapi import APIRouter, Depends, HTTPException, Path, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from database import get_session
from models import Account, Invoice, Order, Transaction

router = APIRouter(prefix="/finance", tags=["finance"])


# ── Schemas ───────────────────────────────────────────────────────────────────

class TransactionCreate(BaseModel):
    client_id: int
    amount: Decimal = Field(..., gt=0, decimal_places=2)
    description: str = Field(..., min_length=1)
    idempotency_key: str = Field(..., min_length=1)
    transaction_type: str = "payment"


class TransactionResponse(BaseModel):
    id: int
    client_id: int
    amount: Decimal
    description: str
    transaction_type: str
    status: str
    created_at: datetime


class TransactionListResponse(BaseModel):
    items: List[TransactionResponse]
    total: int
    skip: int
    limit: int


class AccountBalanceResponse(BaseModel):
    client_id: int
    balance: Decimal
    credit_limit: Decimal
    currency: str = "RUB"
    status: str = "active"


class InvoiceRequest(BaseModel):
    client_id: int
    order_ids: List[int] = Field(..., min_length=1)


class InvoiceResponse(BaseModel):
    invoice_id: int
    client_id: int
    pdf_url: str
    status: str
    created_at: datetime


class RevenueSummaryResponse(BaseModel):
    client_id: int
    total_amount: Decimal
    currency: str = "RUB"
    period_from: datetime
    period_to: datetime


# ── Endpoints ─────────────────────────────────────────────────────────────────

@router.get("/transactions", response_model=TransactionListResponse)
async def list_transactions(
    client_id: Annotated[int, Query(gt=0)],
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    session: AsyncSession = Depends(get_session),
) -> TransactionListResponse:
    txs = (await session.execute(
        select(Transaction).where(Transaction.client_id == client_id)
        .order_by(Transaction.created_at.desc()).offset(skip).limit(limit)
    )).scalars().all()
    total = (await session.execute(
        select(func.count(Transaction.id)).where(Transaction.client_id == client_id)
    )).scalar() or 0
    return TransactionListResponse(items=[TransactionResponse(**tx.to_dict()) for tx in txs],
                                   total=total, skip=skip, limit=limit)


@router.post("/transactions", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
async def create_transaction(data: TransactionCreate, session: AsyncSession = Depends(get_session)) -> TransactionResponse:
    existing = (await session.execute(
        select(Transaction).where(Transaction.idempotency_key == data.idempotency_key)
    )).scalar_one_or_none()
    if existing:
        return TransactionResponse(**existing.to_dict())

    tx = Transaction(client_id=data.client_id, amount=data.amount, description=data.description,
                     transaction_type=data.transaction_type, idempotency_key=data.idempotency_key, status="pending")
    session.add(tx)
    await session.flush()
    return TransactionResponse(**tx.to_dict())


@router.get("/balance/{client_id}", response_model=AccountBalanceResponse)
async def get_balance(
    client_id: Annotated[int, Path(gt=0)],
    session: AsyncSession = Depends(get_session),
) -> AccountBalanceResponse:
    account = (await session.execute(select(Account).where(Account.client_id == client_id))).scalar_one_or_none()
    if not account:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    return AccountBalanceResponse(client_id=client_id, balance=account.balance,
                                  credit_limit=account.credit_limit, status=account.status)


@router.get("/revenue/{client_id}", response_model=RevenueSummaryResponse)
async def get_revenue_summary(
    client_id: Annotated[int, Path(gt=0)],
    revenue_from: Annotated[datetime, Query(alias="from")],
    revenue_to: Annotated[datetime, Query(alias="to")],
    session: AsyncSession = Depends(get_session),
) -> RevenueSummaryResponse:
    if revenue_from >= revenue_to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "'from' must be before 'to'")
    total_result = (await session.execute(
        select(func.coalesce(func.sum(Transaction.amount), 0)).where(
            Transaction.client_id == client_id,
            Transaction.status == "completed",
            Transaction.amount > 0,
            Transaction.created_at >= revenue_from,
            Transaction.created_at < revenue_to,
        )
    )).scalar_one()
    return RevenueSummaryResponse(client_id=client_id, total_amount=Decimal(str(total_result or 0)),
                                  period_from=revenue_from, period_to=revenue_to)


@router.post("/invoices", response_model=InvoiceResponse, status_code=status.HTTP_201_CREATED)
async def generate_invoice(data: InvoiceRequest, session: AsyncSession = Depends(get_session)) -> InvoiceResponse:
    account = (await session.execute(select(Account).where(Account.client_id == data.client_id))).scalar_one_or_none()
    if not account:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")

    unique_ids = list(dict.fromkeys(data.order_ids))
    total = Decimal("0")
    for oid in unique_ids:
        order = (await session.execute(select(Order).where(Order.id == oid))).scalar_one_or_none()
        if not order:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Order {oid} not found")
        if order.client_id != data.client_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Order {oid} does not belong to client {data.client_id}")
        total += Decimal(str(order.total_amount))

    if total <= 0:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Invoice total must be positive")

    inv = Invoice(client_id=data.client_id, total_amount=total, order_ids=unique_ids, status="generated")
    session.add(inv)
    await session.flush()
    return InvoiceResponse(invoice_id=inv.id, client_id=data.client_id,
                           pdf_url=f"/api/v1/finance/invoices/{inv.id}/pdf",
                           status="generated", created_at=inv.created_at)
