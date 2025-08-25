"""Session Manager for MCP Server"""

import json
import uuid
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
import asyncio
import redis.asyncio as redis
from packages.ondc_core.models import UserSession

class SessionManager:
    """Manages user sessions with Redis backend"""
    
    def __init__(self, redis_url: str = "redis://localhost:6379"):
        self.redis_url = redis_url
        self.redis_client = None
        self.session_timeout = timedelta(hours=24)  # 24 hour session timeout
        
    async def initialize(self):
        """Initialize Redis connection"""
        try:
            self.redis_client = redis.from_url(self.redis_url)
            await self.redis_client.ping()
            print("✅ Connected to Redis for session management")
        except Exception as e:
            print(f"⚠️  Redis not available, using in-memory sessions: {e}")
            self.redis_client = None
            # Fallback to in-memory storage
            self._sessions = {}
    
    async def create_session(self, phone_number: Optional[str] = None) -> UserSession:
        """Create a new user session"""
        session_id = str(uuid.uuid4())
        now = datetime.now()
        
        session = UserSession(
            session_id=session_id,
            phone_number=phone_number,
            created_at=now,
            updated_at=now,
            context={
                "conversation_history": [],
                "search_context": {},
                "cart_items": [],
                "delivery_addresses": [],
                "preferences": {}
            }
        )
        
        await self._store_session(session)
        return session
    
    async def get_session(self, session_id: str) -> Optional[UserSession]:
        """Retrieve session by ID"""
        if self.redis_client:
            try:
                session_data = await self.redis_client.get(f"session:{session_id}")
                if session_data:
                    data = json.loads(session_data)
                    return UserSession(**data)
            except Exception as e:
                print(f"Error retrieving session from Redis: {e}")
        else:
            # Fallback to in-memory
            if session_id in self._sessions:
                return self._sessions[session_id]
        
        return None
    
    async def update_session(self, session: UserSession) -> bool:
        """Update existing session"""
        session.updated_at = datetime.now()
        return await self._store_session(session)
    
    async def authenticate_session(self, session_id: str, user_id: str) -> bool:
        """Mark session as authenticated"""
        session = await self.get_session(session_id)
        if session:
            session.user_id = user_id
            session.is_authenticated = True
            return await self.update_session(session)
        return False
    
    async def add_to_context(self, session_id: str, key: str, value: Any) -> bool:
        """Add data to session context"""
        session = await self.get_session(session_id)
        if session:
            session.context[key] = value
            return await self.update_session(session)
        return False
    
    async def get_context(self, session_id: str, key: str) -> Any:
        """Get data from session context"""
        session = await self.get_session(session_id)
        if session:
            return session.context.get(key)
        return None
    
    async def add_message_to_history(self, session_id: str, role: str, content: str, metadata: Dict[str, Any] = None):
        """Add message to conversation history"""
        session = await self.get_session(session_id)
        if session:
            message = {
                "role": role,
                "content": content,
                "timestamp": datetime.now().isoformat(),
                "metadata": metadata or {}
            }
            
            if "conversation_history" not in session.context:
                session.context["conversation_history"] = []
            
            session.context["conversation_history"].append(message)
            
            # Keep only last 50 messages to manage memory
            if len(session.context["conversation_history"]) > 50:
                session.context["conversation_history"] = session.context["conversation_history"][-50:]
            
            await self.update_session(session)
    
    async def get_conversation_history(self, session_id: str, limit: int = 10) -> List[Dict[str, Any]]:
        """Get conversation history"""
        session = await self.get_session(session_id)
        if session and "conversation_history" in session.context:
            return session.context["conversation_history"][-limit:]
        return []
    
    async def delete_session(self, session_id: str) -> bool:
        """Delete a session"""
        if self.redis_client:
            try:
                await self.redis_client.delete(f"session:{session_id}")
                return True
            except Exception as e:
                print(f"Error deleting session from Redis: {e}")
                return False
        else:
            # Fallback to in-memory
            if session_id in self._sessions:
                del self._sessions[session_id]
                return True
        return False
    
    async def _store_session(self, session: UserSession) -> bool:
        """Store session in Redis or in-memory"""
        if self.redis_client:
            try:
                session_data = session.model_dump_json()
                # Set with expiration
                await self.redis_client.setex(
                    f"session:{session.session_id}",
                    int(self.session_timeout.total_seconds()),
                    session_data
                )
                return True
            except Exception as e:
                print(f"Error storing session in Redis: {e}")
                return False
        else:
            # Fallback to in-memory
            self._sessions[session.session_id] = session
            return True
    
    async def cleanup_expired_sessions(self):
        """Clean up expired sessions (for in-memory fallback)"""
        if not self.redis_client:
            # Only needed for in-memory storage
            current_time = datetime.now()
            expired_sessions = []
            
            for session_id, session in self._sessions.items():
                if current_time - session.updated_at > self.session_timeout:
                    expired_sessions.append(session_id)
            
            for session_id in expired_sessions:
                del self._sessions[session_id]
            
            if expired_sessions:
                print(f"Cleaned up {len(expired_sessions)} expired sessions")
    
    async def close(self):
        """Close Redis connection"""
        if self.redis_client:
            await self.redis_client.close()