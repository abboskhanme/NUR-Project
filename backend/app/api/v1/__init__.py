"""API v1 aggregator router."""
from fastapi import APIRouter

from app.api.v1 import (
    auth,
    users,
    customers,
    customer_calls,
    products,
    costing,
    inventory,
    orders,
    service,
    wa_bridge,
    bot_menu,
    finance,
    hr,
    supply,
    taminot,
    telegram,
    notifications,
    reports,
    permissions,
    search,
    debts,
    targets,
    shipping,
    production,
    piecework,
    goals,
    leads,
    system_settings,
    ombor,
)

api_router = APIRouter()
api_router.include_router(auth.router, prefix="/auth", tags=["Auth"])
api_router.include_router(users.router, prefix="/users", tags=["Users"])
api_router.include_router(customers.router, prefix="/customers", tags=["Customers"])
api_router.include_router(customer_calls.router, prefix="/customer-calls", tags=["Customer calls / Mijozlar bilan bog'lanish"])
api_router.include_router(products.router, prefix="/products", tags=["Products"])
api_router.include_router(costing.router, prefix="/costing", tags=["Costing / Tannarx"])
api_router.include_router(inventory.router, prefix="/inventory", tags=["Warehouse / Ombor"])
api_router.include_router(orders.router, prefix="/orders", tags=["Sales / Orders"])
api_router.include_router(service.router, prefix="/service", tags=["Service"])
api_router.include_router(finance.router, prefix="/finance", tags=["Finance"])
api_router.include_router(hr.router, prefix="/hr", tags=["HR"])
api_router.include_router(supply.router, prefix="/supply", tags=["Supply"])
api_router.include_router(taminot.router, prefix="/taminot", tags=["Ta'minot (ichki/tashqi)"])
api_router.include_router(ombor.router, prefix="/ombor", tags=["Kirim-chiqim / Ombor nazorati"])
api_router.include_router(telegram.router, prefix="/telegram", tags=["Telegram Bot"])
api_router.include_router(notifications.router, prefix="/notifications", tags=["Notifications"])
api_router.include_router(reports.router, prefix="/reports", tags=["Reports"])
api_router.include_router(permissions.router, prefix="/permissions", tags=["Permissions"])
api_router.include_router(search.router, prefix="/search", tags=["Search"])
api_router.include_router(debts.router, prefix="/debts", tags=["Debts / Bizning qarzlar"])
api_router.include_router(targets.router, prefix="/targets", tags=["Targets / Maqsadlar"])
api_router.include_router(shipping.router, prefix="/shipping", tags=["Shipping / Yuk chiqarish"])
api_router.include_router(production.router, prefix="/production", tags=["Production / Ishlab chiqarish"])
api_router.include_router(piecework.router, prefix="/production/kpi", tags=["Production / Ishbay KPI"])
api_router.include_router(goals.router, prefix="/goals", tags=["Goals / Oylik maqsadlar"])
api_router.include_router(leads.router, prefix="/leads", tags=["Leads / Marketing"])
api_router.include_router(leads.ingest_router, prefix="/leads", tags=["Leads / Marketing"])
api_router.include_router(wa_bridge.router, prefix="/wa-bridge", tags=["Telegram → WhatsApp"])
api_router.include_router(bot_menu.router, prefix="/bot-menu", tags=["Telegram bot menyusi"])
api_router.include_router(bot_menu.agent_router, prefix="/bot-menu", tags=["Telegram bot menyusi"])
api_router.include_router(system_settings.router, prefix="/system-settings", tags=["System Settings"])
api_router.include_router(system_settings.agent_router, prefix="/system-settings", tags=["System Settings"])
