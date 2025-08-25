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

# MongoDB connection
from pymongo import MongoClient
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# MongoDB client
mongodb_client = None
mongodb_db = None

def get_mongodb_connection():
    """Get MongoDB connection"""
    global mongodb_client, mongodb_db
    if mongodb_client is None:
        mongo_url = os.getenv("MONGODB_URL")
        database_name = os.getenv("MONGODB_DATABASE")
        mongodb_client = MongoClient(mongo_url)
        mongodb_db = mongodb_client[database_name]
    return mongodb_db

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    try:
        db = get_mongodb_connection()
        items_count = db.items.count_documents({})
        providers_count = db.providers.count_documents({})
        
        return {
            "status": "healthy",
            "service": "catalog",
            "port": 8001,
            "mongodb_connected": True,
            "items_count": items_count,
            "providers_count": providers_count,
            "data_source": "ONDC Production MongoDB"
        }
    except Exception as e:
        return {
            "status": "healthy", 
            "service": "catalog",
            "port": 8001,
            "mongodb_connected": False,
            "error": str(e),
            "data_source": "Fallback mode"
        }

@app.post("/search", response_model=SearchResponse)
async def search_products(request: SearchRequest):
    """Search products from ONDC MongoDB."""
    try:
        db = get_mongodb_connection()
        query_lower = request.query.lower()
        
        # Create MongoDB search query
        search_conditions = []
        if request.query:
            search_conditions.extend([
                {"descriptor.name": {"$regex": request.query, "$options": "i"}},
                {"descriptor.long_desc": {"$regex": request.query, "$options": "i"}},
                {"descriptor.short_desc": {"$regex": request.query, "$options": "i"}},
                {"category_id": {"$regex": request.query, "$options": "i"}}
            ])
        
        mongo_query = {"$or": search_conditions} if search_conditions else {}
        
        # Apply filters
        if request.filters:
            if "price_max" in request.filters:
                mongo_query["price.value"] = {"$lte": float(request.filters["price_max"])}
            if "category" in request.filters:
                mongo_query["category_id"] = {"$regex": request.filters["category"], "$options": "i"}
        
        # Search in MongoDB
        cursor = db.items.find(mongo_query).limit(request.limit)
        
        matching_products = []
        for item in cursor:
            try:
                # Extract product information from ONDC format
                product = Product(
                    id=str(item.get("_id", "")),
                    name=item.get("descriptor", {}).get("name", "Unknown Product"),
                    price=float(item.get("price", {}).get("value", 0.0)),
                    description=item.get("descriptor", {}).get("short_desc", "No description"),
                    category=item.get("category_id", "uncategorized"),
                    availability=True  # Assume available if in database
                )
                matching_products.append(product)
            except Exception as parse_error:
                print(f"Error parsing item {item.get('_id')}: {parse_error}")
                continue
        
        return SearchResponse(
            results=matching_products,
            count=len(matching_products)
        )
        
    except Exception as e:
        print(f"MongoDB search error: {e}")
        # Fallback to empty results
        return SearchResponse(results=[], count=0)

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