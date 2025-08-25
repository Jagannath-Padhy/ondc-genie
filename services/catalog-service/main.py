#!/usr/bin/env python3
"""
ONDC Catalog Service
Product catalog and search service for ONDC Commerce platform.
"""

import sys
import os

# Add the project root to Python path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import uvicorn

app = FastAPI(title="ONDC Catalog Service", version="1.0.0")

class SearchRequest(BaseModel):
    query: str
    limit: int = 10
    filters: Optional[Dict[str, Any]] = None

class Product(BaseModel):
    id: str
    name: str
    price: float
    description: str
    category: str
    availability: bool = True

class SearchResponse(BaseModel):
    results: List[Product]
    count: int

# Sample products for testing
SAMPLE_PRODUCTS = [
    Product(
        id="prod_001",
        name="Nike Air Max 90",
        price=85.99,
        description="Comfortable running shoes with air cushioning",
        category="footwear"
    ),
    Product(
        id="prod_002", 
        name="Adidas Ultraboost",
        price=120.00,
        description="High-performance running shoes",
        category="footwear"
    ),
    Product(
        id="prod_003",
        name="Samsung Galaxy Phone",
        price=599.99,
        description="Latest smartphone with advanced features",
        category="electronics"
    )
]

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "catalog",
        "port": 8001,
        "products_count": len(SAMPLE_PRODUCTS)
    }

@app.post("/search", response_model=SearchResponse)
async def search_products(request: SearchRequest):
    """Search products using text matching."""
    try:
        query_lower = request.query.lower()
        matching_products = []
        
        for product in SAMPLE_PRODUCTS:
            if (query_lower in product.name.lower() or 
                query_lower in product.description.lower() or
                query_lower in product.category.lower()):
                matching_products.append(product)
        
        # Apply filters if provided
        if request.filters:
            if "price_max" in request.filters:
                matching_products = [p for p in matching_products if p.price <= request.filters["price_max"]]
            if "category" in request.filters:
                matching_products = [p for p in matching_products if p.category == request.filters["category"]]
        
        # Limit results
        matching_products = matching_products[:request.limit]
        
        return SearchResponse(
            results=matching_products,
            count=len(matching_products)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/products")
async def list_all_products():
    """List all available products."""
    return {
        "products": SAMPLE_PRODUCTS,
        "count": len(SAMPLE_PRODUCTS)
    }

@app.get("/products/{product_id}")
async def get_product_details(product_id: str):
    """Get detailed information about a specific product."""
    product = next((p for p in SAMPLE_PRODUCTS if p.id == product_id), None)
    if not product:
        raise HTTPException(status_code=404, detail="Product not found")
    return product

@app.get("/sync")
async def sync_catalog():
    """Placeholder for catalog sync."""
    return {
        "status": "success", 
        "message": f"Catalog ready with {len(SAMPLE_PRODUCTS)} products"
    }

def main():
    """Start the catalog service."""
    print("Starting ONDC Catalog Service on port 8001...")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8001,
        log_level="info"
    )

if __name__ == "__main__":
    main()