"""MCP Tools Implementation"""

import logging
import uuid
from typing import Dict, Any, List, Optional
from datetime import datetime, timedelta
import asyncio

from .models import Product, CartItem, Cart, Address, Order, OrderStatus
from .session_manager import SessionManager
from services.catalog_service import CatalogService
from services.cart_service import CartService
from services.order_service import OrderService
from services.auth_service import AuthService


logger = logging.getLogger(__name__)


class MCPTools:
    """Implementation of all MCP tools for order journey"""
    
    def __init__(self, session_manager: SessionManager):
        self.session_manager = session_manager
        self.catalog_service = CatalogService()
        self.cart_service = CartService()
        self.order_service = OrderService()
        self.auth_service = AuthService()
        
        logger.info("MCP Tools initialized")
    
    async def initialize(self):
        """Initialize all services"""
        await self.catalog_service.initialize()
        await self.cart_service.initialize()
        await self.order_service.initialize()
        await self.auth_service.initialize()
        logger.info("✅ All MCP services initialized")
    
    # Authentication Tools
    
    async def send_otp(self, phone_number: str, session_id: str) -> Dict[str, Any]:
        """Send OTP to phone number (mock implementation)"""
        try:
            # For POC, we'll generate a mock OTP
            otp = await self.auth_service.generate_otp(phone_number)
            
            # Store phone number in session
            await self.session_manager.add_to_context(session_id, "pending_phone", phone_number)
            await self.session_manager.add_to_context(session_id, "pending_otp", otp)
            
            logger.info(f"Generated OTP {otp} for {phone_number}")
            
            return {
                "success": True,
                "message": f"OTP sent to {phone_number}",
                "otp": otp  # In real implementation, this wouldn't be returned
            }
            
        except Exception as e:
            logger.error(f"Error sending OTP: {e}")
            return {"success": False, "error": str(e)}
    
    async def verify_otp(self, phone_number: str, otp: str, session_id: str) -> Dict[str, Any]:
        """Verify OTP and authenticate user"""
        try:
            # Get pending OTP from session
            pending_phone = await self.session_manager.get_context(session_id, "pending_phone")
            pending_otp = await self.session_manager.get_context(session_id, "pending_otp")
            
            if not pending_phone or not pending_otp:
                return {"success": False, "error": "No OTP request found"}
            
            if phone_number != pending_phone:
                return {"success": False, "error": "Phone number mismatch"}
            
            if otp != pending_otp:
                return {"success": False, "error": "Invalid OTP"}
            
            # Authenticate session
            user_id = f"user_{phone_number}"
            await self.session_manager.authenticate_session(session_id, user_id)
            
            # Clear pending OTP
            await self.session_manager.add_to_context(session_id, "pending_otp", None)
            await self.session_manager.add_to_context(session_id, "authenticated_phone", phone_number)
            
            return {
                "success": True,
                "message": "Authentication successful",
                "user_id": user_id
            }
            
        except Exception as e:
            logger.error(f"Error verifying OTP: {e}")
            return {"success": False, "error": str(e)}
    
    # Product Search Tools
    
    async def search_products(
        self, 
        query: str, 
        session_id: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10
    ) -> Dict[str, Any]:
        """Search products using natural language"""
        try:
            # Store search context
            await self.session_manager.add_to_context(session_id, "last_search_query", query)
            await self.session_manager.add_to_context(session_id, "last_search_filters", filters or {})
            
            # Perform search
            results = await self.catalog_service.search_products(query, filters, limit)
            
            # Store search results in session for follow-up queries
            await self.session_manager.add_to_context(session_id, "last_search_results", results.products)
            
            return {
                "products": [product.model_dump() for product in results.products],
                "total_count": results.total_count,
                "query": query,
                "filters": filters or {}
            }
            
        except Exception as e:
            logger.error(f"Error searching products: {e}")
            return {"error": str(e), "products": []}
    
    # Cart Management Tools
    
    async def add_to_cart(
        self, 
        product_id: str, 
        session_id: str,
        quantity: int = 1
    ) -> Dict[str, Any]:
        """Add product to cart"""
        try:
            # Check if user is authenticated
            session = await self.session_manager.get_session(session_id)
            if not session or not session.is_authenticated:
                return {"success": False, "error": "Please login first"}
            
            # Get product details
            product = await self.catalog_service.get_product(product_id)
            if not product:
                return {"success": False, "error": "Product not found"}
            
            # Add to cart
            result = await self.cart_service.add_to_cart(session_id, product, quantity)
            
            if result:
                return {
                    "success": True,
                    "message": f"Added {quantity}x {product.name} to cart",
                    "product_name": product.name,
                    "quantity": quantity,
                    "price": product.price
                }
            else:
                return {"success": False, "error": "Failed to add to cart"}
                
        except Exception as e:
            logger.error(f"Error adding to cart: {e}")
            return {"success": False, "error": str(e)}
    
    async def view_cart(self, session_id: str) -> Dict[str, Any]:
        """View current cart contents"""
        try:
            cart = await self.cart_service.get_cart(session_id)
            
            if not cart or not cart.items:
                return {"items": [], "total_amount": 0.0}
            
            return {
                "items": [item.model_dump() for item in cart.items],
                "total_amount": cart.total_amount,
                "currency": cart.currency
            }
            
        except Exception as e:
            logger.error(f"Error viewing cart: {e}")
            return {"error": str(e)}
    
    async def update_cart_item(
        self,
        product_id: str,
        quantity: int,
        session_id: str
    ) -> Dict[str, Any]:
        """Update quantity of item in cart"""
        try:
            result = await self.cart_service.update_quantity(session_id, product_id, quantity)
            
            if result:
                return {
                    "success": True,
                    "message": f"Updated quantity to {quantity}"
                }
            else:
                return {"success": False, "error": "Item not found in cart"}
                
        except Exception as e:
            logger.error(f"Error updating cart item: {e}")
            return {"success": False, "error": str(e)}
    
    async def remove_from_cart(self, product_id: str, session_id: str) -> Dict[str, Any]:
        """Remove item from cart"""
        try:
            result = await self.cart_service.remove_from_cart(session_id, product_id)
            
            if result:
                return {
                    "success": True,
                    "message": "Item removed from cart"
                }
            else:
                return {"success": False, "error": "Item not found in cart"}
                
        except Exception as e:
            logger.error(f"Error removing from cart: {e}")
            return {"success": False, "error": str(e)}
    
    # Address Management Tools
    
    async def add_address(
        self,
        name: str,
        phone: str,
        street: str,
        city: str,
        state: str,
        postal_code: str,
        session_id: str,
        is_default: bool = False
    ) -> Dict[str, Any]:
        """Add delivery address"""
        try:
            # Check authentication
            session = await self.session_manager.get_session(session_id)
            if not session or not session.is_authenticated:
                return {"success": False, "error": "Please login first"}
            
            address = Address(
                id=str(uuid.uuid4()),
                name=name,
                phone=phone,
                street=street,
                city=city,
                state=state,
                postal_code=postal_code,
                is_default=is_default
            )
            
            # Store address in session context
            addresses = await self.session_manager.get_context(session_id, "delivery_addresses") or []
            addresses.append(address.model_dump())
            
            # If this is the first address or is_default is True, make it default
            if len(addresses) == 1 or is_default:
                for addr in addresses:
                    addr["is_default"] = (addr["id"] == address.id)
            
            await self.session_manager.add_to_context(session_id, "delivery_addresses", addresses)
            
            return {
                "success": True,
                "message": "Address added successfully",
                "address_id": address.id
            }
            
        except Exception as e:
            logger.error(f"Error adding address: {e}")
            return {"success": False, "error": str(e)}
    
    async def get_addresses(self, session_id: str) -> Dict[str, Any]:
        """Get user's saved addresses"""
        try:
            addresses = await self.session_manager.get_context(session_id, "delivery_addresses") or []
            
            return {
                "addresses": addresses,
                "count": len(addresses)
            }
            
        except Exception as e:
            logger.error(f"Error getting addresses: {e}")
            return {"error": str(e)}
    
    # Order Management Tools
    
    async def checkout(self, address_id: str, session_id: str) -> Dict[str, Any]:
        """Checkout cart and create order"""
        try:
            # Check authentication
            session = await self.session_manager.get_session(session_id)
            if not session or not session.is_authenticated:
                return {"success": False, "error": "Please login first"}
            
            # Get cart
            cart = await self.cart_service.get_cart(session_id)
            if not cart or not cart.items:
                return {"success": False, "error": "Cart is empty"}
            
            # Get delivery address
            addresses = await self.session_manager.get_context(session_id, "delivery_addresses") or []
            address = None
            for addr in addresses:
                if addr["id"] == address_id:
                    address = Address(**addr)
                    break
            
            if not address:
                return {"success": False, "error": "Delivery address not found"}
            
            # Create order
            order = await self.order_service.create_order(
                session_id=session_id,
                user_id=session.user_id,
                cart=cart,
                delivery_address=address
            )
            
            if order:
                # Clear cart after successful order
                await self.cart_service.clear_cart(session_id)
                
                return {
                    "success": True,
                    "message": "Order placed successfully",
                    "order_id": order.id,
                    "total_amount": order.total_amount,
                    "estimated_delivery": order.estimated_delivery.isoformat() if order.estimated_delivery else None
                }
            else:
                return {"success": False, "error": "Failed to create order"}
                
        except Exception as e:
            logger.error(f"Error during checkout: {e}")
            return {"success": False, "error": str(e)}
    
    async def get_orders(self, session_id: str, limit: int = 10) -> Dict[str, Any]:
        """Get user's order history"""
        try:
            # Check authentication
            session = await self.session_manager.get_session(session_id)
            if not session or not session.is_authenticated:
                return {"success": False, "error": "Please login first"}
            
            orders = await self.order_service.get_user_orders(session.user_id, limit)
            
            return {
                "orders": [order.model_dump() for order in orders],
                "count": len(orders)
            }
            
        except Exception as e:
            logger.error(f"Error getting orders: {e}")
            return {"error": str(e)}
    
    async def track_order(self, order_id: str, session_id: str) -> Dict[str, Any]:
        """Track order status"""
        try:
            # Check authentication
            session = await self.session_manager.get_session(session_id)
            if not session or not session.is_authenticated:
                return {"success": False, "error": "Please login first"}
            
            order = await self.order_service.get_order(order_id)
            
            if not order:
                return {"success": False, "error": "Order not found"}
            
            # Check if order belongs to user
            if order.user_id != session.user_id:
                return {"success": False, "error": "Order not found"}
            
            return {
                "order_id": order.id,
                "status": order.status.value,
                "total_amount": order.total_amount,
                "created_at": order.created_at.isoformat(),
                "estimated_delivery": order.estimated_delivery.isoformat() if order.estimated_delivery else None,
                "items_count": len(order.items)
            }
            
        except Exception as e:
            logger.error(f"Error tracking order: {e}")
            return {"error": str(e)}
    
    async def close(self):
        """Close all services"""
        await self.catalog_service.close()
        await self.cart_service.close()
        await self.order_service.close()
        await self.auth_service.close()
        logger.info("MCP Tools closed")