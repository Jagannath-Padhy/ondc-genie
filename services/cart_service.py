"""Cart Service for Shopping Cart Management"""

import logging
from typing import Optional, List, Dict, Any
from datetime import datetime
import json

try:
    from ..mcp_server.models import Cart, CartItem, Product
except ImportError:
    from mcp_server.models import Cart, CartItem, Product

logger = logging.getLogger(__name__)


class CartService:
    """Service for managing shopping carts"""
    
    def __init__(self):
        """Initialize cart service"""
        self.carts = {}  # In-memory storage: session_id -> Cart
        logger.info("Cart Service initialized")
    
    async def initialize(self):
        """Initialize cart service (for compatibility)"""
        logger.info("Cart Service ready")
        return True
    
    async def create_cart(self, session_id: str) -> Cart:
        """Create a new cart for a session"""
        cart = Cart(
            id=f"cart_{session_id}",
            session_id=session_id,
            items=[],
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        self.carts[session_id] = cart
        logger.info(f"Created cart for session: {session_id}")
        return cart
    
    async def get_cart(self, session_id: str) -> Optional[Cart]:
        """Get cart for a session"""
        if session_id not in self.carts:
            # Create a new cart if it doesn't exist
            return await self.create_cart(session_id)
        return self.carts[session_id]
    
    async def add_to_cart(
        self, 
        session_id: str, 
        product: Product, 
        quantity: int = 1
    ) -> Cart:
        """Add a product to cart"""
        cart = await self.get_cart(session_id)
        
        # Check if product already exists in cart
        existing_item = None
        for item in cart.items:
            if item.product_id == product.id:
                existing_item = item
                break
        
        if existing_item:
            # Update quantity
            existing_item.quantity += quantity
            existing_item.updated_at = datetime.now()
            logger.info(f"Updated quantity for product {product.id} in cart")
        else:
            # Add new item
            cart_item = CartItem(
                id=f"item_{len(cart.items) + 1}",
                product_id=product.id,
                product_name=product.name,
                product_price=product.price,
                quantity=quantity,
                added_at=datetime.now()
            )
            cart.items.append(cart_item)
            logger.info(f"Added product {product.id} to cart")
        
        # Update cart metadata
        cart.updated_at = datetime.now()
        cart.total_items = sum(item.quantity for item in cart.items)
        cart.total_amount = sum(
            item.product_price * item.quantity for item in cart.items
        )
        
        return cart
    
    async def update_cart_item(
        self,
        session_id: str,
        product_id: str,
        quantity: int
    ) -> Optional[Cart]:
        """Update cart item quantity"""
        cart = await self.get_cart(session_id)
        
        for item in cart.items:
            if item.product_id == product_id:
                if quantity <= 0:
                    # Remove item if quantity is 0 or less
                    cart.items.remove(item)
                    logger.info(f"Removed product {product_id} from cart")
                else:
                    item.quantity = quantity
                    item.updated_at = datetime.now()
                    logger.info(f"Updated quantity for product {product_id}")
                
                # Update cart totals
                cart.updated_at = datetime.now()
                cart.total_items = sum(item.quantity for item in cart.items)
                cart.total_amount = sum(
                    item.product_price * item.quantity for item in cart.items
                )
                return cart
        
        logger.warning(f"Product {product_id} not found in cart")
        return None
    
    async def remove_from_cart(
        self,
        session_id: str,
        product_id: str
    ) -> Optional[Cart]:
        """Remove a product from cart"""
        return await self.update_cart_item(session_id, product_id, 0)
    
    async def clear_cart(self, session_id: str) -> Cart:
        """Clear all items from cart"""
        cart = await self.get_cart(session_id)
        cart.items = []
        cart.total_items = 0
        cart.total_amount = 0.0
        cart.updated_at = datetime.now()
        logger.info(f"Cleared cart for session: {session_id}")
        return cart
    
    async def get_cart_summary(self, session_id: str) -> Dict[str, Any]:
        """Get cart summary with calculated totals"""
        cart = await self.get_cart(session_id)
        
        subtotal = cart.total_amount
        tax_rate = 0.18  # 18% GST
        tax_amount = subtotal * tax_rate
        delivery_charge = 50.0 if subtotal < 500 else 0.0
        total = subtotal + tax_amount + delivery_charge
        
        return {
            "cart_id": cart.id,
            "items": len(cart.items),
            "total_items": cart.total_items,
            "subtotal": round(subtotal, 2),
            "tax_amount": round(tax_amount, 2),
            "delivery_charge": round(delivery_charge, 2),
            "total": round(total, 2),
            "currency": "INR"
        }
    
    async def apply_coupon(
        self,
        session_id: str,
        coupon_code: str
    ) -> Dict[str, Any]:
        """Apply coupon to cart (mock implementation)"""
        cart = await self.get_cart(session_id)
        
        # Mock coupon codes
        coupons = {
            "WELCOME10": {"discount": 10, "type": "percentage"},
            "SAVE100": {"discount": 100, "type": "fixed"},
            "FREESHIP": {"discount": 0, "type": "free_shipping"}
        }
        
        if coupon_code.upper() not in coupons:
            return {
                "success": False,
                "message": "Invalid coupon code"
            }
        
        coupon = coupons[coupon_code.upper()]
        cart.applied_coupon = coupon_code
        
        return {
            "success": True,
            "message": f"Coupon {coupon_code} applied successfully",
            "discount": coupon["discount"],
            "type": coupon["type"]
        }
    
    async def save_cart_state(self, session_id: str) -> bool:
        """Save cart state (for persistence - not implemented)"""
        # In a real implementation, this would save to database
        cart = self.carts.get(session_id)
        if cart:
            logger.info(f"Cart state saved for session: {session_id}")
            return True
        return False
    
    async def load_cart_state(self, session_id: str) -> bool:
        """Load cart state (for persistence - not implemented)"""
        # In a real implementation, this would load from database
        logger.info(f"Cart state loaded for session: {session_id}")
        return True