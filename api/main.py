import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import bcrypt
from fastapi import Depends, FastAPI, Request
from fastapi.responses import ORJSONResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.middleware.cors import CORSMiddleware

import config
from database import Base, engine, get_session, session_maker
from models import Account, Batch, Order, OrderItem, Route, RoutePoint, Stock, Transaction, User, Product
from routers.catalog import router as catalog_router
from routers.finance import router as finance_router
from routers.identity import router as identity_router
from routers.logistics import router as logistics_router
from routers.orders import router as orders_router
from routers.warehouse import router as warehouse_router

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

app = FastAPI(
    title="GastroRoute API",
    version="1.0.0",
    openapi_url="/api/openapi.json",
    default_response_class=ORJSONResponse,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=config.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST", "DELETE", "PATCH", "PUT", "OPTIONS"],
    allow_headers=["*"],
)


@app.middleware("http")
async def db_middleware(request: Request, call_next):
    session = session_maker()
    request.state.db = session
    try:
        response = await call_next(request)
        await session.commit()
        return response
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


prefix = "/api/v1"
app.include_router(identity_router, prefix=prefix)
app.include_router(catalog_router, prefix=prefix)
app.include_router(orders_router, prefix=prefix)
app.include_router(warehouse_router, prefix=prefix)
app.include_router(logistics_router, prefix=prefix)
app.include_router(finance_router, prefix=prefix)


@app.post("/api/v1/seed", tags=["dev"])
async def seed_data(session: AsyncSession = Depends(get_session)) -> dict:
    """Populate the DB with demo data. Safe to call multiple times."""
    if (await session.execute(select(User))).first():
        return {"status": "already seeded"}

    now = datetime.now(timezone.utc)

    def hp(pw: str) -> str:
        return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode("ascii")

    # Users
    admin = User(username="admin", email="admin@gastroroute.ru", password_hash=hp("admin123"), is_active=True)
    driver = User(username="driver1", email="driver1@gastroroute.ru", password_hash=hp("driver123"), is_active=True)
    client = User(username="client1", email="client1@gastroroute.ru", password_hash=hp("client123"), is_active=True)
    for u in (admin, driver, client):
        session.add(u)
    await session.flush()

    # Products
    p1 = Product(name="Хлеб белый", category="Выпечка", price=Decimal("45.00"), sku="BRD-001", is_deleted=False, in_stock=True)
    p2 = Product(name="Молоко 2.5%", category="Молочные", price=Decimal("78.50"), sku="MLK-001", is_deleted=False, in_stock=True)
    p3 = Product(name="Сыр Гауда", category="Сыры", price=Decimal("650.00"), sku="CHS-001", is_deleted=False, in_stock=True)
    p4 = Product(name="Куриное филе", category="Мясо", price=Decimal("380.00"), sku="CHK-001", is_deleted=False, in_stock=True)
    p5 = Product(name="Яблоко Голден", category="Фрукты", price=Decimal("120.00"), sku="APL-001", is_deleted=False, in_stock=True)
    for p in (p1, p2, p3, p4, p5):
        session.add(p)
    await session.flush()

    # Orders for admin (client_id = admin.id = 1)
    for i, (s, days) in enumerate([("draft", 1), ("confirmed", 2), ("delivered", -1)]):
        order = Order(client_id=admin.id, client_name=admin.username,
                      total_amount=Decimal(str(150 + i * 230)), status=s,
                      delivery_date=now + timedelta(days=days))
        session.add(order)
        await session.flush()
        session.add(OrderItem(order_id=order.id, product_id=p1.id, product_name=p1.name,
                              quantity=2 + i, unit_price=p1.price,
                              total=p1.price * (2 + i), status="pending"))
    await session.flush()

    # Finance account + transactions for admin
    session.add(Account(client_id=admin.id, balance=Decimal("15000.00"),
                        credit_limit=Decimal("50000.00"), status="active"))
    session.add(Transaction(client_id=admin.id, amount=Decimal("5000.00"),
                            description="Оплата заказа #1", transaction_type="payment",
                            idempotency_key="seed-tx-1", status="completed"))
    session.add(Transaction(client_id=admin.id, amount=Decimal("3500.00"),
                            description="Оплата заказа #2", transaction_type="payment",
                            idempotency_key="seed-tx-2", status="completed"))

    # Route (in_progress)
    route = Route(vehicle_id=1, driver_id=driver.id, driver_name=driver.username,
                  status="in_progress", start_time=now - timedelta(hours=2))
    session.add(route)
    await session.flush()
    session.add(RoutePoint(route_id=route.id, client_id=admin.id,
                           address="ул. Ленина, 10", sequence=1, status="delivered"))
    session.add(RoutePoint(route_id=route.id, client_id=client.id,
                           address="ул. Пушкина, 5", sequence=2, status="pending"))

    # Stock for p1
    batch = Batch(product_id=p1.id, quantity_received=200, unit_type="шт",
                  expiry_date=now + timedelta(days=30), batch_reference="BATCH-001", status="in_stock")
    session.add(batch)
    await session.flush()
    session.add(Stock(batch_id=batch.id, product_id=p1.id, product_name=p1.name,
                      quantity_available=200, quantity_reserved=0, unit_type="шт",
                      cell_location="A1-001", expiry_date=now + timedelta(days=30),
                      batch_reference="BATCH-001"))
    await session.flush()
    return {"status": "seeded", "users": ["admin/admin123", "driver1/driver123", "client1/client123"]}
