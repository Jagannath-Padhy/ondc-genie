"""Order Service for Order Management"""

import logging
import uuid
from typing import List, Optional, Dict, Any
from datetime import datetime, timedelta

try:
    from ..mcp_server.models import Order, OrderStatus, Cart, Address
except ImportError:
    from mcp_server.models import Order, OrderStatus, Cart, Address

logger = logging.getLogger(__name__)


class OrderService:
    """Service for managing orders"""
    
    def __init__(self):
        """Initialize order service"""
        self.orders = {}  # In-memory storage: order_id -> Order
        self.user_orders = {}  # user_id -> List[order_id]
        logger.info("Order Service initialized")
    
    async def initialize(self):
        """Initialize order service (for compatibility)"""
        logger.info("Order Service ready")
        return True
    
    async def create_order(
        self,
        session_id: str,
        user_id: str,
        cart: Cart,
        delivery_address: Address,
        payment_method: str = "COD"
    ) -> Order:
        """Create a new order from cart"""
        
        # Generate order ID
        order_id = f"ORD{datetime.now().strftime('%Y%m%d')}{str(uuid.uuid4())[:8].upper()}"
        
        # Calculate totals
        subtotal = cart.total_amount
        tax_amount = subtotal * 0.18  # 18% GST
        delivery_charge = 50.0 if subtotal < 500 else 0.0
        total_amount = subtotal + tax_amount + delivery_charge
        
        # Create order items from cart items
        order_items = []
        for idx, cart_item in enumerate(cart.items):
            order_item = {
                "id": f"{order_id}_item_{idx + 1}",
                "product_id": cart_item.product_id,
                "product_name": cart_item.product_name,
                "quantity": cart_item.quantity,
                "unit_price": cart_item.product_price,
                "total_price": cart_item.product_price * cart_item.quantity
            }
            order_items.append(order_item)
        
        # Create order
        order = Order(
            id=order_id,
            user_id=user_id,
            session_id=session_id,
            items=order_items,
            subtotal=subtotal,
            tax_amount=tax_amount,
            delivery_charge=delivery_charge,
            total_amount=total_amount,
            currency="INR",
            status=OrderStatus.PENDING,
            payment_method=payment_method,
            payment_status="PENDING" if payment_method != "COD" else "NOT_REQUIRED",
            delivery_address=delivery_address.model_dump(),
            created_at=datetime.now(),
            updated_at=datetime.now()
        )
        
        # Store order
        self.orders[order_id] = order
        
        # Update user orders mapping
        if user_id not in self.user_orders:
            self.user_orders[user_id] = []
        self.user_orders[user_id].append(order_id)
        
        logger.info(f"Created order {order_id} for user {user_id}")
        
        # Simulate order confirmation after a short delay
        if payment_method == "COD":
            order.status = OrderStatus.CONFIRMED
            order.updated_at = datetime.now()
        
        return order
    
    async def get_order(self, order_id: str) -> Optional[Order]:
        """Get order by ID"""
        return self.orders.get(order_id)
    
    async def get_user_orders(
        self,
        user_id: str,
        limit: int = 10,
        offset: int = 0
    ) -> List[Order]:
        """Get orders for a user"""
        if user_id not in self.user_orders:
            return []
        
        user_order_ids = self.user_orders[user_id]
        # Sort by most recent first
        user_order_ids = sorted(
            user_order_ids,
            key=lambda oid: self.orders[oid].created_at,
            reverse=True
        )
        
        # Apply pagination
        paginated_ids = user_order_ids[offset:offset + limit]
        
        return [self.orders[oid] for oid in paginated_ids]
    
    async def update_order_status(
        self,
        order_id: str,
        status: OrderStatus,
        notes: Optional[str] = None
    ) -> Optional[Order]:
        """Update order status"""
        order = self.orders.get(order_id)
        if not order:
            logger.warning(f"Order {order_id} not found")
            return None
        
        # Validate status transition
        if not self._is_valid_status_transition(order.status, status):
            logger.error(f"Invalid status transition from {order.status} to {status}")
            return None
        
        # Update status
        order.status = status
        order.updated_at = datetime.now()
        
        # Add to status history
        if not hasattr(order, 'status_history'):
            order.status_history = []
        
        order.status_history.append({
            "status": status.value,
            "timestamp": datetime.now().isoformat(),
            "notes": notes
        })
        
        # Update delivery/completion times based on status
        if status == OrderStatus.SHIPPED:
            order.shipped_at = datetime.now()
            # Estimate delivery in 3-5 days
            order.estimated_delivery = datetime.now() + timedelta(days=4)
        elif status == OrderStatus.DELIVERED:
            order.delivered_at = datetime.now()
        elif status == OrderStatus.CANCELLED:
            order.cancelled_at = datetime.now()
        
        logger.info(f"Updated order {order_id} status to {status}")
        return order
    
    async def cancel_order(
        self,
        order_id: str,
        reason: str
    ) -> Optional[Order]:
        """Cancel an order"""
        order = self.orders.get(order_id)
        if not order:
            return None
        
        # Check if order can be cancelled
        if order.status in [OrderStatus.DELIVERED, OrderStatus.CANCELLED]:
            logger.error(f"Cannot cancel order in {order.status} status")
            return None
        
        # Update status
        order.status = OrderStatus.CANCELLED
        order.cancelled_at = datetime.now()
        order.cancellation_reason = reason
        order.updated_at = datetime.now()
        
        # Process refund if payment was made
        if order.payment_status == "COMPLETED":
            order.refund_status = "INITIATED"
            order.refund_amount = order.total_amount
            order.refund_initiated_at = datetime.now()
        
        logger.info(f"Cancelled order {order_id} with reason: {reason}")
        return order
    
    async def track_order(self, order_id: str) -> Dict[str, Any]:
        """Get order tracking information"""
        order = self.orders.get(order_id)
        if not order:
            return {"error": "Order not found"}
        
        tracking_info = {
            "order_id": order.id,
            "status": order.status.value,
            "created_at": order.created_at.isoformat(),
            "updated_at": order.updated_at.isoformat(),
            "delivery_address": order.delivery_address,
            "tracking_updates": []
        }
        
        # Generate tracking updates based on status
        if order.status >= OrderStatus.CONFIRMED:
            tracking_info["tracking_updates"].append({
                "status": "Order Confirmed",
                "timestamp": order.created_at.isoformat(),
                "description": "Your order has been confirmed"
            })
        
        if order.status >= OrderStatus.PROCESSING:
            processing_time = order.created_at + timedelta(hours=2)
            tracking_info["tracking_updates"].append({
                "status": "Processing",
                "timestamp": processing_time.isoformat(),
                "description": "Your order is being processed"
            })
        
        if order.status >= OrderStatus.SHIPPED:
            if hasattr(order, 'shipped_at'):
                tracking_info["tracking_updates"].append({
                    "status": "Shipped",
                    "timestamp": order.shipped_at.isoformat(),
                    "description": "Your order has been shipped",
                    "carrier": "BlueDart",
                    "tracking_number": f"BD{order.id[:8]}"
                })
                
                if hasattr(order, 'estimated_delivery'):
                    tracking_info["estimated_delivery"] = order.estimated_delivery.isoformat()
        
        if order.status == OrderStatus.DELIVERED:
            if hasattr(order, 'delivered_at'):
                tracking_info["tracking_updates"].append({
                    "status": "Delivered",
                    "timestamp": order.delivered_at.isoformat(),
                    "description": "Your order has been delivered"
                })
        
        if order.status == OrderStatus.CANCELLED:
            if hasattr(order, 'cancelled_at'):
                tracking_info["tracking_updates"].append({
                    "status": "Cancelled",
                    "timestamp": order.cancelled_at.isoformat(),
                    "description": f"Order cancelled: {getattr(order, 'cancellation_reason', 'User requested')}"
                })
        
        return tracking_info
    
    async def process_payment(
        self,
        order_id: str,
        payment_details: Dict[str, Any]
    ) -> Dict[str, Any]:
        """Process payment for an order (mock implementation)"""
        order = self.orders.get(order_id)
        if not order:
            return {"success": False, "error": "Order not found"}
        
        # Mock payment processing
        if payment_details.get("method") == "UPI":
            # Simulate UPI payment
            order.payment_status = "COMPLETED"
            order.payment_id = f"PAY{str(uuid.uuid4())[:8].upper()}"
            order.payment_completed_at = datetime.now()
            order.status = OrderStatus.CONFIRMED
            
            return {
                "success": True,
                "payment_id": order.payment_id,
                "message": "Payment successful"
            }
        
        return {
            "success": False,
            "error": "Payment method not supported"
        }
    
    def _is_valid_status_transition(
        self,
        current: OrderStatus,
        new: OrderStatus
    ) -> bool:
        """Check if status transition is valid"""
        # Define valid transitions
        valid_transitions = {
            OrderStatus.PENDING: [OrderStatus.CONFIRMED, OrderStatus.CANCELLED],
            OrderStatus.CONFIRMED: [OrderStatus.PROCESSING, OrderStatus.CANCELLED],
            OrderStatus.PROCESSING: [OrderStatus.SHIPPED, OrderStatus.CANCELLED],
            OrderStatus.SHIPPED: [OrderStatus.DELIVERED, OrderStatus.CANCELLED],
            OrderStatus.DELIVERED: [],  # No transitions from delivered
            OrderStatus.CANCELLED: []  # No transitions from cancelled
        }
        
        return new in valid_transitions.get(current, [])