"""Data models for MCP server"""

from typing import List, Optional, Dict, Any
from pydantic import BaseModel
from datetime import datetime
from enum import Enum


class UserSession(BaseModel):
    """User session model"""
    session_id: str
    user_id: Optional[str] = None
    phone_number: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    context: Dict[str, Any] = {}
    is_authenticated: bool = False


class Product(BaseModel):
    """ONDC compliant product model"""
    id: str
    name: str
    description: str
    price: float
    currency: str = "INR"
    category: str
    brand: Optional[str] = None
    images: List[str] = []
    attributes: Dict[str, Any] = {}
    seller_id: str
    available: bool = True
    stock_quantity: int = 0


class CartItem(BaseModel):
    """Cart item model"""
    product_id: str
    quantity: int = 1
    price: float
    product_name: str
    seller_id: str


class Cart(BaseModel):
    """Shopping cart model"""
    session_id: str
    items: List[CartItem] = []
    total_amount: float = 0.0
    currency: str = "INR"
    created_at: datetime
    updated_at: datetime


class Address(BaseModel):
    """Delivery address model"""
    id: str
    name: str
    phone: str
    street: str
    city: str
    state: str
    postal_code: str
    is_default: bool = False


class OrderStatus(str, Enum):
    """Order status enum"""
    PENDING = "pending"
    CONFIRMED = "confirmed"
    PROCESSING = "processing"
    SHIPPED = "shipped"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class Order(BaseModel):
    """Order model"""
    id: str
    session_id: str
    user_id: str
    items: List[CartItem]
    delivery_address: Address
    total_amount: float
    currency: str = "INR"
    status: OrderStatus = OrderStatus.PENDING
    created_at: datetime
    estimated_delivery: Optional[datetime] = None


class SearchQuery(BaseModel):
    """Search query model"""
    query: str
    filters: Dict[str, Any] = {}
    limit: int = 10
    offset: int = 0


class SearchResult(BaseModel):
    """Search result model"""
    products: List[Product]
    total_count: int
    query: str
    filters: Dict[str, Any] = {}


class HumanReadableProduct(BaseModel):
    """Human-readable product representation"""
    id: str
    display_text: str
    price_text: str
    availability_text: str
    category_text: str
    description_text: str
    raw_data: Product


class HumanReadableSearchResult(BaseModel):
    """Human-readable search result model"""
    readable_products: List[HumanReadableProduct]
    total_count: int
    query: str
    summary_text: str
    filters: Dict[str, Any] = {}


class MCPRequest(BaseModel):
    """MCP request model"""
    tool: str
    arguments: Dict[str, Any] = {}
    session_id: str


class MCPResponse(BaseModel):
    """MCP response model"""
    success: bool
    result: Any = None
    error: Optional[str] = None
    session_id: str