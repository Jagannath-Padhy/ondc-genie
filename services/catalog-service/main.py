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

from fastapi import FastAPI, HTTPException, BackgroundTasks
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
import uvicorn
import asyncio
from datetime import datetime

app = FastAPI(title="ONDC Catalog Service", version="1.0.0")

# Global sync status tracker
sync_status = {
    "is_running": False,
    "started_at": None,
    "completed_at": None,
    "total_items": 0,
    "processed_items": 0,
    "error": None
}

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

class HumanSearchResponse(BaseModel):
    readable_results: List[dict]
    count: int
    summary: str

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
        mongo_url = os.getenv("DB_URI")
        # Extract database name from connection string
        # Format: mongodb+srv://.../<database_name>
        if mongo_url:
            database_name = mongo_url.split('/')[-1].split('?')[0]
        else:
            database_name = "catalog_db"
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

@app.post("/search/readable", response_model=HumanSearchResponse)
async def search_products_readable(request: SearchRequest):
    """Search products and return human-readable results."""
    try:
        # Import and initialize catalog service
        from packages.ondc_core.services.catalog_service import CatalogService
        
        catalog_service = CatalogService()
        await catalog_service.initialize()
        
        # Perform human-readable search
        readable_result = await catalog_service.search_products_readable(
            query=request.query,
            filters=request.filters,
            limit=request.limit
        )
        
        # Convert to API response format
        readable_results = []
        for readable_product in readable_result.readable_products:
            readable_results.append({
                "id": readable_product.id,
                "display": readable_product.display_text,
                "price": readable_product.price_text,
                "availability": readable_product.availability_text,
                "category": readable_product.category_text,
                "description": readable_product.description_text
            })
        
        return HumanSearchResponse(
            readable_results=readable_results,
            count=readable_result.total_count,
            summary=readable_result.summary_text
        )
        
    except Exception as e:
        return HumanSearchResponse(
            readable_results=[],
            count=0,
            summary=f"❌ Search failed: {str(e)}"
        )

@app.post("/search", response_model=SearchResponse)
async def search_products(request: SearchRequest):
    """Search products using Gemini-powered vector search with MongoDB fallback."""
    try:
        # Primary: Use Gemini-powered vector search through CatalogService
        try:
            from packages.ondc_core.services.catalog_service import CatalogService
            
            catalog_service = CatalogService()
            await catalog_service.initialize()
            
            # Perform vector search
            search_result = await catalog_service.search_products(
                query=request.query,
                filters=request.filters,
                limit=request.limit
            )
            
            # Convert to API response format
            matching_products = []
            for product in search_result.products:
                matching_products.append(Product(
                    id=product.id,
                    name=product.name,
                    price=product.price,
                    description=product.description,
                    category=product.category,
                    availability=product.available
                ))
            
            return SearchResponse(
                results=matching_products,
                count=len(matching_products)
            )
            
        except Exception as vector_error:
            print(f"Vector search failed, falling back to MongoDB: {vector_error}")
            
            # Fallback: Direct MongoDB search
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
        print(f"Search error: {e}")
        # Final fallback to empty results
        return SearchResponse(results=[], count=0)

@app.get("/products")
async def list_all_products(limit: int = 50):
    """List all available products from Qdrant vector store."""
    try:
        from packages.ai_core.search.qdrant_search import QdrantVectorSearch
        
        # Get products from Qdrant using scroll API
        import requests
        response = requests.post(
            f"http://localhost:6333/collections/ondc_products/points/scroll",
            json={
                "limit": limit,
                "with_payload": True,
                "with_vector": False
            }
        )
        
        if response.status_code == 200:
            data = response.json()
            points = data.get("result", {}).get("points", [])
            
            products = []
            for point in points:
                payload = point.get("payload", {})
                products.append({
                    "id": payload.get("original_id", payload.get("id", "")),
                    "name": payload.get("name", "Unknown Product"),
                    "price": payload.get("price", 0.0),
                    "category": payload.get("category", ""),
                    "brand": payload.get("brand", ""),
                    "available": payload.get("available", True)
                })
            
            return {
                "products": products,
                "count": len(products),
                "source": "qdrant_vector_store"
            }
        else:
            # Fallback to MongoDB if Qdrant is not available
            db = get_mongodb_connection()
            cursor = db.items.find({}).limit(limit)
            
            products = []
            for item in cursor:
                products.append({
                    "id": str(item.get("_id", "")),
                    "name": item.get("descriptor", {}).get("name", "Unknown Product"),
                    "price": float(item.get("price", {}).get("value", 0.0)),
                    "category": item.get("category_id", ""),
                    "available": True
                })
            
            return {
                "products": products,
                "count": len(products),
                "source": "mongodb_fallback"
            }
            
    except Exception as e:
        return {
            "products": [],
            "count": 0,
            "error": str(e),
            "source": "error_fallback"
        }

@app.get("/products/{product_id}")
async def get_product_details(product_id: str):
    """Get detailed information about a specific product."""
    try:
        # Try to find product in Qdrant first
        import requests
        response = requests.post(
            f"http://localhost:6333/collections/ondc_products/points/scroll",
            json={
                "limit": 1000,
                "with_payload": True,
                "with_vector": False,
                "filter": {
                    "must": [
                        {
                            "key": "original_id",
                            "match": {"value": product_id}
                        }
                    ]
                }
            }
        )
        
        if response.status_code == 200:
            data = response.json()
            points = data.get("result", {}).get("points", [])
            
            if points:
                payload = points[0].get("payload", {})
                return {
                    "id": payload.get("original_id", payload.get("id", "")),
                    "name": payload.get("name", "Unknown Product"),
                    "description": payload.get("description", ""),
                    "short_description": payload.get("short_description", ""),
                    "price": payload.get("price", 0.0),
                    "currency": payload.get("currency", "INR"),
                    "category": payload.get("category", ""),
                    "brand": payload.get("brand", ""),
                    "images": payload.get("images", []),
                    "available": payload.get("available", True),
                    "stock_quantity": payload.get("stock_quantity", 0),
                    "attributes": payload.get("attributes", {}),
                    "returnable": payload.get("returnable", False),
                    "cod_available": payload.get("cod_available", False),
                    "return_window": payload.get("return_window", ""),
                    "source": "qdrant_vector_store"
                }
        
        # Fallback to MongoDB
        db = get_mongodb_connection()
        item = db.items.find_one({"_id": product_id}) or db.items.find_one({"itemId": product_id})
        
        if item:
            return {
                "id": str(item.get("_id", "")),
                "name": item.get("descriptor", {}).get("name", "Unknown Product"),
                "description": item.get("descriptor", {}).get("long_desc", ""),
                "short_description": item.get("descriptor", {}).get("short_desc", ""),
                "price": float(item.get("price", {}).get("value", 0.0)),
                "currency": item.get("price", {}).get("currency", "INR"),
                "category": item.get("category_id", ""),
                "images": item.get("descriptor", {}).get("images", []),
                "available": True,
                "source": "mongodb_fallback"
            }
        
        raise HTTPException(status_code=404, detail="Product not found")
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error retrieving product: {str(e)}")

async def run_catalog_sync():
    """Background task to run catalog sync"""
    global sync_status
    
    try:
        sync_status.update({
            "is_running": True,
            "started_at": datetime.utcnow().isoformat(),
            "completed_at": None,
            "error": None
        })
        
        # Import and initialize catalog service
        from packages.ondc_core.services.catalog_service import CatalogService
        from packages.ai_core.search.qdrant_search import QdrantVectorSearch
        
        # Initialize services
        catalog_service = CatalogService()
        await catalog_service.initialize()
        
        # Get MongoDB total count
        total_items = await catalog_service.mongodb_service.get_total_items_count()
        sync_status["total_items"] = total_items
        
        # Trigger complete catalog sync
        await catalog_service._sync_mongodb_to_vector_store()
        
        # Update completion status
        sync_status.update({
            "is_running": False,
            "completed_at": datetime.utcnow().isoformat(),
            "processed_items": total_items
        })
        
    except Exception as e:
        sync_status.update({
            "is_running": False,
            "completed_at": datetime.utcnow().isoformat(),
            "error": str(e)
        })

@app.post("/sync")
async def sync_catalog(background_tasks: BackgroundTasks):
    """Unified endpoint to sync complete ONDC catalog from MongoDB to Qdrant."""
    global sync_status
    
    # Check if sync is already running
    if sync_status.get("is_running"):
        return {
            "status": "info",
            "message": "Sync is already running",
            "started_at": sync_status.get("started_at")
        }
    
    # Start sync in background
    background_tasks.add_task(run_catalog_sync)
    
    return {
        "status": "success",
        "message": "Catalog sync started in background",
        "details": {
            "check_status_at": "/sync/status"
        }
    }

@app.get("/sync/status")
async def get_sync_status():
    """Get current catalog and vector database status."""
    global sync_status
    
    try:
        from packages.ai_core.search.qdrant_search import QdrantVectorSearch
        from packages.shared.database import get_mongodb_service
        
        # Get Qdrant stats
        qdrant = QdrantVectorSearch()
        qdrant_stats = qdrant.get_stats()
        
        # Get MongoDB stats
        mongodb_service = await get_mongodb_service()
        mongodb_total = await mongodb_service.get_total_items_count()
        
        result = {
            "status": "success",
            "mongodb": {
                "total_items": mongodb_total,
                "connection": "connected"
            },
            "qdrant": {
                "total_points": qdrant_stats.get("total_points", 0),
                "indexed_vectors": qdrant_stats.get("indexed_vectors_count", 0),
                "collection_status": qdrant_stats.get("status", "unknown"),
                "segments": qdrant_stats.get("segments_count", 0)
            },
            "sync_coverage": f"{(qdrant_stats.get('total_points', 0) / mongodb_total * 100):.1f}%" if mongodb_total > 0 else "0%",
            "sync_process": {
                "is_running": sync_status.get("is_running", False),
                "started_at": sync_status.get("started_at"),
                "completed_at": sync_status.get("completed_at"),
                "total_items": sync_status.get("total_items", 0),
                "processed_items": sync_status.get("processed_items", 0),
                "error": sync_status.get("error")
            }
        }
        
        return result
        
    except Exception as e:
        return {
            "status": "error",
            "message": f"Could not get sync status: {str(e)}",
            "sync_process": sync_status
        }

async def run_catalog_refresh():
    """Background task to refresh catalog with collection clear"""
    global sync_status
    
    try:
        sync_status.update({
            "is_running": True,
            "started_at": datetime.utcnow().isoformat(),
            "completed_at": None,
            "error": None,
            "processed_items": 0
        })
        
        # Import and initialize catalog service
        from packages.ondc_core.services.catalog_service import CatalogService
        
        catalog_service = CatalogService()
        await catalog_service.initialize()
        
        # Get MongoDB total count
        total_items = await catalog_service.mongodb_service.get_total_items_count()
        sync_status["total_items"] = total_items
        
        # Trigger enhanced payload refresh (includes clear)
        await catalog_service.refresh_vector_store_with_enhanced_payload()
        
        # Update completion status
        sync_status.update({
            "is_running": False,
            "completed_at": datetime.utcnow().isoformat(),
            "processed_items": total_items
        })
        
    except Exception as e:
        sync_status.update({
            "is_running": False,
            "completed_at": datetime.utcnow().isoformat(),
            "error": str(e)
        })

@app.post("/sync/refresh")
async def refresh_vector_store_with_enhanced_payload(background_tasks: BackgroundTasks):
    """Clear and re-ingest vector store with enhanced comprehensive payload data."""
    global sync_status
    
    # Check if sync is already running
    if sync_status.get("is_running"):
        return {
            "status": "info",
            "message": "Sync is already running",
            "started_at": sync_status.get("started_at")
        }
    
    # Start refresh in background
    background_tasks.add_task(run_catalog_refresh)
    
    return {
        "status": "success",
        "message": "Catalog refresh started in background (will clear existing data)",
        "details": {
            "action": "clear_and_re_ingest",
            "check_status_at": "/sync/status"
        }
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