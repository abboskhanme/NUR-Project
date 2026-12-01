"""All SQLAlchemy models — import here so Alembic can autogenerate migrations."""
from app.db.base import Base
from app.models.user import Role, User, UserAvatar, UserRole
from app.models.customer import Customer
from app.models.product import Product, Inventory
from app.models.order import Order, OrderItem, Payment
from app.models.service import ServiceCategory, ServiceTicket, ServiceVisit
from app.models.finance import (
    Account,
    FinanceCategory,
    FinanceTransaction,
    ExchangeRate,
)
from app.models.hr import (
    Department,
    Position,
    Employee,
    SalaryRate,
    Attendance,
    SalaryAdvance,
    SalaryAdjustment,
    PayrollRun,
    PayrollItem,
)
from app.models.supply import (
    Vendor,
    Item,
    GoodsReceipt,
    VendorPayment,
    StockMovement,
)
from app.models.system import (
    Notification, AuditLog, FileRecord, TelegramOrder, MonthlyGoal, SystemSetting,
)
from app.models.debt import DebtProduct, DebtTransaction
from app.models.target import Target, TargetContribution
from app.models.taminot import (
    TaminotProduct, TaminotPurchaseList, TaminotPurchaseListItem, TaminotSupplier,
    TaminotTransaction,
)
from app.models.costing import CostingMaterial, ProductRecipe, ProductRecipeItem
from app.models.shipping import Shipment
from app.models.production import ProductionRecord
from app.models.piecework import PieceRate, PieceWork
from app.models.customer_call import CustomerCall
from app.models.ombor import (
    OmborAttachment, OmborCount, OmborCountLine, OmborIssue, OmborIssueLine, OmborMovement,
    OmborNormLink, OmborProductPhoto, OmborReceipt, OmborReceiptLine,
)
from app.models.lead import Lead, LeadEvent
from app.models.wa_bridge import ChannelPost
from app.models.bot_menu import BotMenuImage, BotMenuItem

__all__ = [
    "Base",
    "Role",
    "User",
    "UserAvatar",
    "UserRole",
    "Customer",
    "Product",
    "Inventory",
    "Order",
    "OrderItem",
    "Payment",
    "ServiceTicket",
    "ServiceVisit",
    "ServiceCategory",
    "Account",
    "FinanceCategory",
    "FinanceTransaction",
    "ExchangeRate",
    "Department",
    "Position",
    "Employee",
    "SalaryRate",
    "Attendance",
    "SalaryAdvance",
    "SalaryAdjustment",
    "PayrollRun",
    "PayrollItem",
    "Vendor",
    "Item",
    "GoodsReceipt",
    "VendorPayment",
    "StockMovement",
    "Notification",
    "AuditLog",
    "FileRecord",
    "TelegramOrder",
    "MonthlyGoal",
    "DebtProduct",
    "DebtTransaction",
    "Target",
    "TargetContribution",
    "TaminotSupplier",
    "TaminotProduct",
    "TaminotTransaction",
    "CostingMaterial",
    "ProductRecipe",
    "ProductRecipeItem",
    "Shipment",
    "ProductionRecord",
    "PieceRate",
    "PieceWork",
    "CustomerCall",
    "OmborReceipt",
    "OmborReceiptLine",
    "OmborIssue",
    "OmborIssueLine",
    "OmborCount",
    "OmborCountLine",
    "OmborMovement",
    "OmborAttachment",
    "OmborNormLink",
    "OmborProductPhoto",
    "Lead",
    "ChannelPost",
    "BotMenuItem",
    "BotMenuImage",
    "LeadEvent",
    "SystemSetting",
]
