#!/usr/bin/env python3
"""
ONDC RAG Service
Handles vector search and semantic similarity for product catalog.
"""

import sys
import os
sys.path.append(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from services.catalog_service import CatalogService
from vector_store.qdrant_store import QdrantVectorStore
import uvicorn
import asyncio

app = FastAPI(title="ONDC RAG Service", version="1.0.0")

# Global service instances
catalog_service = None
vector_store = None

class SearchRequest(BaseModel):
    query: str
    limit: int = 10
    filters: Optional[Dict[str, Any]] = None

class SearchResponse(BaseModel):
    results: List[Dict[str, Any]]
    count: int

@app.on_event("startup")
async def startup_event():
    """Initialize services on startup."""
    global catalog_service, vector_store
    
    # Initialize vector store
    vector_store = QdrantVectorStore()
    await vector_store.initialize()
    
    # Initialize catalog service
    catalog_service = CatalogService()
    await catalog_service.initialize()
    
    print("RAG Service initialized successfully")

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {"status": "healthy", "service": "rag"}

@app.post("/search", response_model=SearchResponse)
async def search_products(request: SearchRequest):
    """Search products using semantic similarity."""
    try:
        results = await catalog_service.search_products(
            query=request.query,
            limit=request.limit,
            filters=request.filters
        )
        
        return SearchResponse(
            results=results,
            count=len(results)
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/sync")
async def sync_catalog():
    """Sync MongoDB catalog to vector store."""
    try:
        await catalog_service.sync_mongodb_to_vector_store()
        return {"status": "success", "message": "Catalog synced successfully"}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

def main():
    """Start the RAG service."""
    uvicorn.run(
        "main:app",
        host="0.0.0.0",
        port=8001,
        log_level="info",
        reload=True
    )

if __name__ == "__main__":
    main()