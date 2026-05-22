"""All ORM models for the GastroRoute monolith."""
from datetime import datetime
from decimal import Decimal

from sqlalchemy import (
    Boolean, DECIMAL, DateTime, Float, ForeignKey,
    Integer, String, func,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import mapped_column

from database import Base


# ── Identity ──────────────────────────────────────────────────────────────────

class User(Base):
    __tablename__ = "users"
    id: int = mapped_column(Integer, primary_key=True)
    username: str = mapped_column(String(50), nullable=False, unique=True, index=True)
    email: str = mapped_column(String(255), nullable=False, unique=True, index=True)
    password_hash: str = mapped_column(String(255), nullable=False)
    is_active: bool = mapped_column(Boolean, default=True, nullable=False, index=True)
    is_superuser: bool = mapped_column(Boolean, default=False, nullable=False)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "username": self.username, "email": self.email,
            "roles": ["superuser"] if self.is_superuser else ["user"],
            "is_active": self.is_active,
        }


# ── Catalog ───────────────────────────────────────────────────────────────────

class Product(Base):
    __tablename__ = "products"
    id: int = mapped_column(Integer, primary_key=True)
    name: str = mapped_column(String(255), nullable=False, index=True)
    category: str = mapped_column(String(100), nullable=False, index=True)
    price: float = mapped_column(Float, nullable=False)
    sku: str = mapped_column(String(50), nullable=False, unique=True, index=True)
    in_stock: bool = mapped_column(Boolean, default=True, nullable=False)
    is_deleted: bool = mapped_column(Boolean, default=False, nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {"id": self.id, "name": self.name, "category": self.category,
                "price": self.price, "sku": self.sku, "in_stock": self.in_stock}


# ── Orders ────────────────────────────────────────────────────────────────────

class Order(Base):
    __tablename__ = "orders"
    id: int = mapped_column(Integer, primary_key=True)
    client_id: int = mapped_column(Integer, nullable=False, index=True)
    client_name: str = mapped_column(String(255), nullable=False)
    total_amount: Decimal = mapped_column(DECIMAL(15, 2), nullable=False)
    status: str = mapped_column(String(50), default="draft", nullable=False, index=True)
    delivery_date: datetime = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    route_id: int = mapped_column(Integer, nullable=True, index=True)
    notes: str = mapped_column(String(500), nullable=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "client_id": self.client_id, "client_name": self.client_name,
            "total_amount": float(self.total_amount), "status": self.status,
            "delivery_date": self.delivery_date, "route_id": self.route_id,
            "created_at": self.created_at,
        }


class OrderItem(Base):
    __tablename__ = "order_items"
    id: int = mapped_column(Integer, primary_key=True)
    order_id: int = mapped_column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    product_id: int = mapped_column(Integer, nullable=False, index=True)
    product_name: str = mapped_column(String(255), nullable=False)
    quantity: float = mapped_column(Float, nullable=False)
    unit_price: Decimal = mapped_column(DECIMAL(15, 2), nullable=False)
    total: Decimal = mapped_column(DECIMAL(15, 2), nullable=False)
    status: str = mapped_column(String(50), default="pending", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class OrderStatusHistory(Base):
    __tablename__ = "order_status_history"
    id: int = mapped_column(Integer, primary_key=True)
    order_id: int = mapped_column(Integer, ForeignKey("orders.id", ondelete="CASCADE"), nullable=False, index=True)
    old_status: str = mapped_column(String(50), nullable=True)
    new_status: str = mapped_column(String(50), nullable=False)
    changed_by: str = mapped_column(String(100), nullable=True)
    notes: str = mapped_column(String(500), nullable=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)


# ── Warehouse ─────────────────────────────────────────────────────────────────

class Batch(Base):
    __tablename__ = "batches"
    id: int = mapped_column(Integer, primary_key=True)
    product_id: int = mapped_column(Integer, nullable=False, index=True)
    quantity_received: float = mapped_column(Float, nullable=False)
    unit_type: str = mapped_column(String(50), nullable=False)
    expiry_date: datetime = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    batch_reference: str = mapped_column(String(100), nullable=False, unique=True, index=True)
    status: str = mapped_column(String(50), default="in_stock", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


class Stock(Base):
    __tablename__ = "stock"
    id: int = mapped_column(Integer, primary_key=True)
    batch_id: int = mapped_column(Integer, ForeignKey("batches.id", ondelete="RESTRICT"), nullable=False, index=True)
    product_id: int = mapped_column(Integer, nullable=False, index=True)
    product_name: str = mapped_column(String(255), nullable=False)
    quantity_available: float = mapped_column(Float, nullable=False, default=0)
    quantity_reserved: float = mapped_column(Float, nullable=False, default=0)
    unit_type: str = mapped_column(String(50), nullable=False)
    cell_location: str = mapped_column(String(100), nullable=False, index=True)
    expiry_date: datetime = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    batch_reference: str = mapped_column(String(100), nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "batch_id": self.batch_id, "product_id": self.product_id,
            "product_name": self.product_name, "available": self.quantity_available,
            "reserved": self.quantity_reserved,
            "total": self.quantity_available + self.quantity_reserved,
            "cell_location": self.cell_location, "expiry_date": self.expiry_date,
        }


class Reservation(Base):
    __tablename__ = "reservations"
    id: int = mapped_column(Integer, primary_key=True)
    stock_id: int = mapped_column(Integer, ForeignKey("stock.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: int = mapped_column(Integer, nullable=False, index=True)
    product_id: int = mapped_column(Integer, nullable=False, index=True)
    quantity: float = mapped_column(Float, nullable=False)
    status: str = mapped_column(String(50), default="active", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


# ── Finance ───────────────────────────────────────────────────────────────────

class Account(Base):
    __tablename__ = "accounts"
    id: int = mapped_column(Integer, primary_key=True)
    client_id: int = mapped_column(Integer, nullable=False, unique=True, index=True)
    balance: Decimal = mapped_column(DECIMAL(15, 2), default=0, nullable=False)
    credit_limit: Decimal = mapped_column(DECIMAL(15, 2), default=100000, nullable=False)
    status: str = mapped_column(String(50), default="active", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class Invoice(Base):
    __tablename__ = "invoices"
    id: int = mapped_column(Integer, primary_key=True)
    client_id: int = mapped_column(Integer, ForeignKey("accounts.client_id", ondelete="RESTRICT"), nullable=False, index=True)
    total_amount: Decimal = mapped_column(DECIMAL(15, 2), nullable=False)
    order_ids: list = mapped_column(JSONB, nullable=False)
    status: str = mapped_column(String(50), default="generated", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "client_id": self.client_id,
            "total_amount": float(self.total_amount),
            "order_ids": list(self.order_ids) if self.order_ids else [],
            "status": self.status, "created_at": self.created_at,
        }


class Transaction(Base):
    __tablename__ = "transactions"
    id: int = mapped_column(Integer, primary_key=True)
    client_id: int = mapped_column(Integer, ForeignKey("accounts.client_id", ondelete="RESTRICT"), nullable=False, index=True)
    amount: Decimal = mapped_column(DECIMAL(15, 2), nullable=False)
    description: str = mapped_column(String(500), nullable=False)
    transaction_type: str = mapped_column(String(50), nullable=False, index=True)
    status: str = mapped_column(String(50), default="pending", nullable=False, index=True)
    idempotency_key: str = mapped_column(String(255), unique=True, nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False, index=True)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "client_id": self.client_id, "amount": float(self.amount),
            "description": self.description, "transaction_type": self.transaction_type,
            "status": self.status, "created_at": self.created_at,
        }


# ── Logistics ─────────────────────────────────────────────────────────────────

class Route(Base):
    __tablename__ = "routes"
    id: int = mapped_column(Integer, primary_key=True)
    vehicle_id: int = mapped_column(Integer, nullable=False, index=True)
    driver_id: int = mapped_column(Integer, nullable=False, index=True)
    driver_name: str = mapped_column(String(255), nullable=False)
    status: str = mapped_column(String(50), default="planning", nullable=False, index=True)
    total_weight: float = mapped_column(Float, default=0, nullable=False)
    total_volume: float = mapped_column(Float, default=0, nullable=False)
    total_distance: float = mapped_column(Float, default=0, nullable=False)
    start_time: datetime = mapped_column(DateTime(timezone=True), nullable=False)
    estimated_end_time: datetime = mapped_column(DateTime(timezone=True), nullable=True)
    actual_end_time: datetime = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)

    def to_dict(self) -> dict:
        return {
            "id": self.id, "vehicle_id": self.vehicle_id, "driver_name": self.driver_name,
            "status": self.status, "total_weight": self.total_weight,
            "total_volume": self.total_volume, "created_at": self.created_at,
        }


class RoutePoint(Base):
    __tablename__ = "route_points"
    id: int = mapped_column(Integer, primary_key=True)
    route_id: int = mapped_column(Integer, ForeignKey("routes.id", ondelete="CASCADE"), nullable=False, index=True)
    client_id: int = mapped_column(Integer, nullable=False, index=True)
    address: str = mapped_column(String(500), nullable=False)
    sequence: int = mapped_column(Integer, nullable=False)
    status: str = mapped_column(String(50), default="pending", nullable=False, index=True)
    notes: str = mapped_column(String(500), nullable=True)
    arrived_at: datetime = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: datetime = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)


class RouteAssignment(Base):
    __tablename__ = "route_assignments"
    id: int = mapped_column(Integer, primary_key=True)
    route_id: int = mapped_column(Integer, ForeignKey("routes.id", ondelete="CASCADE"), nullable=False, index=True)
    route_point_id: int = mapped_column(Integer, ForeignKey("route_points.id", ondelete="CASCADE"), nullable=False, index=True)
    order_id: int = mapped_column(Integer, nullable=False, index=True, unique=True)
    status: str = mapped_column(String(50), default="assigned", nullable=False, index=True)
    created_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: datetime = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
