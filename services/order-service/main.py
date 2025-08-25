#!/usr/bin/env python3
"""
ONDC Order Service
Cart and order management service for ONDC Commerce platform.
"""

import sys
import os
from datetime import datetime
from typing import Dict, List, Any, Optional
import uuid

# Add the project root to Python path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
import uvicorn

app = FastAPI(title="ONDC Order Service", version="1.0.0")

class CartItem(BaseModel):
    product_id: str
    product_name: str = "Unknown Product"
    quantity: int
    price: float
    added_at: datetime

class Cart(BaseModel):
    session_id: str
    items: List[CartItem]
    total_amount: float = 0.0
    updated_at: datetime

class AddToCartRequest(BaseModel):
    session_id: str
    product_id: str
    quantity: int = 1
    product_name: Optional[str] = "Unknown Product"
    price: Optional[float] = 0.0

class CreateOrderRequest(BaseModel):
    session_id: str
    delivery_address: Optional[Dict[str, Any]] = None

class Order(BaseModel):
    order_id: str
    session_id: str
    items: List[CartItem]
    total_amount: float
    delivery_address: Optional[Dict[str, Any]]
    status: str = "created"
    created_at: datetime

# In-memory storage (replace with database in production)
carts_db: Dict[str, Cart] = {}
orders_db: Dict[str, Order] = {}

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "order",
        "port": 8002,
        "active_carts": len(carts_db),
        "total_orders": len(orders_db)
    }

@app.post("/cart/add")
async def add_to_cart(request: AddToCartRequest):
    """Add item to cart."""
    try:
        # Get or create cart
        if request.session_id not in carts_db:
            carts_db[request.session_id] = Cart(
                session_id=request.session_id,
                items=[],
                updated_at=datetime.now()
            )
        
        cart = carts_db[request.session_id]
        
        # Check if item already exists in cart
        existing_item = None
        for item in cart.items:
            if item.product_id == request.product_id:
                existing_item = item
                break
        
        if existing_item:
            # Update quantity
            existing_item.quantity += request.quantity
        else:
            # Add new item
            new_item = CartItem(
                product_id=request.product_id,
                product_name=request.product_name or "Unknown Product",
                quantity=request.quantity,
                price=request.price or 0.0,
                added_at=datetime.now()
            )
            cart.items.append(new_item)
        
        # Update cart total
        cart.total_amount = sum(item.price * item.quantity for item in cart.items)
        cart.updated_at = datetime.now()
        
        return {
            "success": True,
            "message": "Item added to cart",
            "cart_total": cart.total_amount,
            "items_count": len(cart.items)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/cart/{session_id}")
async def get_cart(session_id: str):
    """Get cart contents."""
    if session_id not in carts_db:
        return Cart(session_id=session_id, items=[], updated_at=datetime.now())
    
    return carts_db[session_id]

@app.delete("/cart/{session_id}/{product_id}")
async def remove_from_cart(session_id: str, product_id: str):
    """Remove item from cart."""
    try:
        if session_id not in carts_db:
            raise HTTPException(status_code=404, detail="Cart not found")
        
        cart = carts_db[session_id]
        
        # Find and remove item
        cart.items = [item for item in cart.items if item.product_id != product_id]
        
        # Update total
        cart.total_amount = sum(item.price * item.quantity for item in cart.items)
        cart.updated_at = datetime.now()
        
        return {
            "success": True,
            "message": "Item removed from cart",
            "cart_total": cart.total_amount,
            "items_count": len(cart.items)
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/orders/create")
async def create_order(request: CreateOrderRequest):
    """Create order from cart."""
    try:
        if request.session_id not in carts_db:
            raise HTTPException(status_code=404, detail="Cart not found")
        
        cart = carts_db[request.session_id]
        
        if not cart.items:
            raise HTTPException(status_code=400, detail="Cart is empty")
        
        # Create order
        order_id = str(uuid.uuid4())
        order = Order(
            order_id=order_id,
            session_id=request.session_id,
            items=cart.items.copy(),
            total_amount=cart.total_amount,
            delivery_address=request.delivery_address,
            created_at=datetime.now()
        )
        
        orders_db[order_id] = order
        
        # Clear cart after order creation
        carts_db[request.session_id] = Cart(
            session_id=request.session_id,
            items=[],
            updated_at=datetime.now()
        )
        
        return {
            "order_id": order_id,
            "status": "created",
            "total_amount": order.total_amount,
            "items_count": len(order.items),
            "message": "Order created successfully"
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/orders/{order_id}")
async def get_order_details(order_id: str):
    """Get order details."""
    if order_id not in orders_db:
        raise HTTPException(status_code=404, detail="Order not found")
    
    return orders_db[order_id]

@app.get("/orders/session/{session_id}")
async def get_session_orders(session_id: str):
    """Get all orders for a session."""
    session_orders = [order for order in orders_db.values() if order.session_id == session_id]
    return {
        "session_id": session_id,
        "orders": session_orders,
        "count": len(session_orders)
    }

def main():
    """Start the order service."""
    print("Starting ONDC Order Service on port 8002...")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8002,
        log_level="info"
    )

if __name__ == "__main__":
    main()