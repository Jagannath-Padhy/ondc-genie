#!/usr/bin/env python3
"""
ONDC Chat API Service
Conversational interface service for ONDC Commerce platform.
"""

import sys
import os

# Add the project root to Python path
project_root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, project_root)

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel
from typing import Dict, Any, List, Optional
import uvicorn
import httpx
import asyncio

app = FastAPI(title="ONDC Chat API", version="1.0.0")

class ChatRequest(BaseModel):
    message: str
    session_id: str

class ChatResponse(BaseModel):
    response: str
    session_id: str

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

@app.get("/health")
async def health_check():
    """Health check endpoint."""
    return {
        "status": "healthy",
        "service": "chat-api",
        "port": 8000
    }

@app.post("/chat", response_model=ChatResponse)
async def chat_endpoint(request: ChatRequest):
    """Enhanced chat endpoint with semantic product search capabilities."""
    try:
        user_message = request.message.lower().strip()
        
        # Check if the message looks like a product search query
        search_keywords = ['find', 'search', 'looking for', 'want', 'need', 'show me', 'get me']
        is_search_query = any(keyword in user_message for keyword in search_keywords)
        
        if is_search_query:
            # Extract search terms by removing common words
            stop_words = {'i', 'am', 'is', 'are', 'find', 'search', 'looking', 'for', 'want', 'need', 'show', 'me', 'get', 'can', 'you', 'please', 'help'}
            search_terms = [word for word in user_message.split() if word not in stop_words]
            search_query = ' '.join(search_terms)
            
            if search_query:
                # Perform semantic search using catalog service
                try:
                    async with httpx.AsyncClient() as client:
                        search_response = await client.post(
                            "http://localhost:8001/search/readable",
                            json={"query": search_query, "limit": 5},
                            timeout=10.0
                        )
                        
                        if search_response.status_code == 200:
                            search_data = search_response.json()
                            readable_results = search_data.get("readable_results", [])
                            
                            if readable_results:
                                response = f"🛍️ I found {len(readable_results)} products for '{search_query}':\n\n"
                                
                                for i, product in enumerate(readable_results[:3], 1):
                                    response += f"{i}. {product.get('display', '')}\n"
                                    response += f"   {product.get('price', '')}\n"
                                    response += f"   {product.get('availability', '')}\n"
                                    response += f"   {product.get('category', '')}\n\n"
                                
                                if len(readable_results) > 3:
                                    response += f"...and {len(readable_results) - 3} more products.\n\n"
                                
                                response += "Would you like more details about any of these products?"
                                
                                return ChatResponse(
                                    response=response,
                                    session_id=request.session_id
                                )
                            else:
                                response = f"😔 I couldn't find any products matching '{search_query}'. Try different keywords or browse our categories."
                                return ChatResponse(
                                    response=response,
                                    session_id=request.session_id
                                )
                
                except Exception as search_error:
                    print(f"Search API failed: {search_error}")
                    # Fall back to basic response
        
        # Handle greeting and general conversation
        greetings = ['hello', 'hi', 'hey', 'good morning', 'good afternoon', 'good evening']
        if any(greeting in user_message for greeting in greetings):
            response = "👋 Hello! Welcome to our ONDC marketplace! I can help you:\n\n🔍 Find products - just say 'find red shoes' or 'looking for smartphones'\n📱 Browse categories\n💰 Compare prices\n📦 Check availability\n\nWhat would you like to shop for today?"
        elif 'help' in user_message:
            response = "🤖 I'm your shopping assistant! Here's what I can do:\n\n🔍 **Search Products**: Say 'find Nike shoes' or 'looking for laptops'\n📱 **Browse**: Ask about categories like 'show electronics'\n💰 **Compare**: I can help you compare prices and features\n📦 **Check Stock**: Ask about product availability\n\nJust tell me what you're looking for!"
        elif 'categories' in user_message or 'browse' in user_message:
            response = "📂 **Popular Categories**:\n\n👕 Fashion & Clothing\n📱 Electronics & Tech\n🏠 Home & Kitchen\n👟 Sports & Fitness\n📚 Books & Media\n🍕 Food & Beverages\n\nWhich category interests you? Just say something like 'show me electronics' or 'find fashion items'."
        else:
            # Try to interpret as a search query anyway
            if len(user_message) > 3:  # Avoid very short messages
                try:
                    async with httpx.AsyncClient() as client:
                        search_response = await client.post(
                            "http://localhost:8001/search/readable",
                            json={"query": user_message, "limit": 3},
                            timeout=10.0
                        )
                        
                        if search_response.status_code == 200:
                            search_data = search_response.json()
                            readable_results = search_data.get("readable_results", [])
                            
                            if readable_results:
                                response = f"🤔 I think you might be looking for these products:\n\n"
                                
                                for i, product in enumerate(readable_results, 1):
                                    response += f"{i}. {product.get('display', '')}\n"
                                    response += f"   {product.get('price', '')}\n\n"
                                
                                response += "Was this helpful? You can also try saying 'find [product name]' for better results!"
                                
                                return ChatResponse(
                                    response=response,
                                    session_id=request.session_id
                                )
                
                except Exception:
                    pass
            
            # Default response
            response = f"🤖 I received your message: '{request.message}'\n\n💡 **Try these commands**:\n• 'find red sneakers'\n• 'looking for smartphones'\n• 'show me electronics'\n• 'help' for more options\n\nWhat would you like to shop for?"
        
        return ChatResponse(
            response=response,
            session_id=request.session_id
        )
        
    except Exception as e:
        return ChatResponse(
            response=f"🛠️ Sorry, I encountered an issue: {str(e)}\n\nPlease try again or contact support if the problem persists.",
            session_id=request.session_id
        )

@app.get("/session/{session_id}/history")
async def get_session_history(session_id: str):
    """Get chat history for a session."""
    return {
        "session_id": session_id,
        "messages": [],
        "message": "Session history endpoint ready"
    }

@app.delete("/session/{session_id}")
async def clear_session(session_id: str):
    """Clear session history."""
    return {
        "session_id": session_id,
        "message": "Session cleared"
    }

@app.post("/search", response_model=SearchResponse)
async def search_products(request: SearchRequest):
    """Search products by proxying to catalog service or handling directly."""
    try:
        # Try to proxy to catalog service first
        async with httpx.AsyncClient() as client:
            try:
                response = await client.post(
                    "http://localhost:8001/search",
                    json=request.dict(),
                    timeout=10.0
                )
                if response.status_code == 200:
                    data = response.json()
                    return SearchResponse(**data)
            except Exception as proxy_error:
                print(f"Catalog service proxy failed: {proxy_error}")
        
        # Fallback: Direct MongoDB search (simplified version)
        from pymongo import MongoClient
        from dotenv import load_dotenv
        
        load_dotenv()
        mongo_url = os.getenv("MONGODB_URL")
        database_name = os.getenv("MONGODB_DATABASE")
        
        if not mongo_url:
            return SearchResponse(results=[], count=0)
        
        client = MongoClient(mongo_url)
        db = client[database_name]
        
        # Simple text search
        search_conditions = [
            {"descriptor.name": {"$regex": request.query, "$options": "i"}},
            {"category_id": {"$regex": request.query, "$options": "i"}}
        ]
        
        mongo_query = {"$or": search_conditions}
        cursor = db.items.find(mongo_query).limit(request.limit)
        
        results = []
        for item in cursor:
            try:
                product = Product(
                    id=str(item.get("_id", "")),
                    name=item.get("descriptor", {}).get("name", "Unknown Product"),
                    price=float(item.get("price", {}).get("value", 0.0)),
                    description=item.get("descriptor", {}).get("short_desc", "No description"),
                    category=item.get("category_id", "uncategorized"),
                    availability=True
                )
                results.append(product)
            except Exception:
                continue
        
        client.close()
        return SearchResponse(results=results, count=len(results))
        
    except Exception as e:
        print(f"Search error: {e}")
        return SearchResponse(results=[], count=0)

def main():
    """Start the chat API service."""
    print("Starting ONDC Chat API Service on port 8000...")
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info"
    )

if __name__ == "__main__":
    main()