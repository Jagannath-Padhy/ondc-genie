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
from typing import Dict, Any
import uvicorn

app = FastAPI(title="ONDC Chat API", version="1.0.0")

class ChatRequest(BaseModel):
    message: str
    session_id: str

class ChatResponse(BaseModel):
    response: str
    session_id: str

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
    """Chat endpoint for conversational commerce."""
    try:
        # Placeholder response - will be enhanced with actual AI logic
        response = f"Hello! I received your message: '{request.message}'. How can I help you shop today?"
        
        return ChatResponse(
            response=response,
            session_id=request.session_id
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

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