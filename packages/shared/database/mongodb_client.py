"""MongoDB Client and Connection Manager"""

import logging
import os
from typing import Optional, Dict, Any, List
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection
from pymongo.errors import ServerSelectionTimeoutError, ConnectionFailure
import asyncio

logger = logging.getLogger(__name__)


class MongoDBClient:
    """MongoDB client for async operations"""
    
    def __init__(self, connection_string: str = None):
        """Initialize MongoDB client"""
        self.connection_string = connection_string or self._get_connection_string()
        self.client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None
        
        # Extract database name from DB_URI if available
        db_uri = os.getenv("DB_URI")
        if db_uri and '/' in db_uri:
            # Extract database name from connection string: mongodb+srv://.../<database_name>?...
            self.database_name = db_uri.split('/')[-1].split('?')[0]
        else:
            self.database_name = os.getenv("MONGODB_DATABASE", "catalog_db")
        
        logger.info(f"MongoDB client initialized with database: {self.database_name}")
    
    def _get_connection_string(self) -> str:
        """Build MongoDB connection string from environment variables"""
        # Check if development mode
        is_development = os.getenv("IS_DEVELOPMENT", "true").lower() == "true"
        
        if is_development:
            # Use DB_URI in development (production DB connection)
            db_uri = os.getenv("DB_URI") or os.getenv("MONGODB_URL", "mongodb://localhost:27017/catalog_db")
            return db_uri
        else:
            # Use credentials for production
            username = os.getenv("MONGODB_USERNAME", "")
            password = os.getenv("MONGODB_PASSWORD", "")
            url = os.getenv("MONGODB_URL", "localhost:27017")
            database = os.getenv("MONGODB_DATABASE", "catalog_db")
            
            if username and password:
                return f"mongodb://{username}:{password}@{url}/{database}"
            else:
                return f"mongodb://{url}/{database}"
    
    async def connect(self) -> bool:
        """Connect to MongoDB"""
        try:
            self.client = AsyncIOMotorClient(
                self.connection_string,
                serverSelectionTimeoutMS=10000,  # 10 second timeout
                connectTimeoutMS=10000,
                socketTimeoutMS=10000,
                maxPoolSize=50,  # Max connections in pool
                minPoolSize=5,   # Min connections in pool
                maxIdleTimeMS=30000,  # Max idle time
            )
            
            # Test connection
            await self.client.admin.command('ping')
            
            self.database = self.client[self.database_name]
            logger.info(f"✅ Connected to MongoDB database: {self.database_name}")
            return True
            
        except (ServerSelectionTimeoutError, ConnectionFailure) as e:
            logger.error(f"❌ Failed to connect to MongoDB: {e}")
            return False
        except Exception as e:
            logger.error(f"❌ Unexpected error connecting to MongoDB: {e}")
            return False
    
    async def close(self):
        """Close MongoDB connection"""
        if self.client:
            self.client.close()
            logger.info("MongoDB connection closed")
    
    def get_collection(self, collection_name: str) -> AsyncIOMotorCollection:
        """Get a collection from the database"""
        if self.database is None:
            raise ConnectionError("Database not connected")
        return self.database[collection_name]
    
    async def health_check(self) -> Dict[str, Any]:
        """Check MongoDB health"""
        try:
            if not self.client:
                return {"status": "disconnected", "error": "Client not initialized"}
            
            # Ping the database
            await self.client.admin.command('ping')
            
            # Get database stats
            stats = await self.database.command("dbStats")
            
            return {
                "status": "connected",
                "database": self.database_name,
                "collections": stats.get("collections", 0),
                "dataSize": stats.get("dataSize", 0),
                "indexSize": stats.get("indexSize", 0),
                "connection_string": self.connection_string.split("@")[-1] if "@" in self.connection_string else self.connection_string  # Hide credentials
            }
            
        except Exception as e:
            return {"status": "error", "error": str(e)}


class MongoDBService:
    """Service layer for MongoDB operations"""
    
    def __init__(self, client: MongoDBClient):
        self.client = client
    
    # Items collection operations
    async def search_items(
        self, 
        query: str = "",
        filters: Dict[str, Any] = None,
        limit: int = 10,
        skip: int = 0
    ) -> List[Dict[str, Any]]:
        """Search items in the catalog"""
        try:
            collection = self.client.get_collection("items")
            
            # Build aggregation pipeline
            pipeline = []
            
            # Match stage for basic filtering
            match_stage = {"isDeleted": {"$ne": True}}
            
            if filters:
                # Category filter
                if "category_id" in filters:
                    match_stage["category_id"] = filters["category_id"]
                
                # Price range filter
                if "price_range" in filters:
                    price_range = filters["price_range"]
                    price_filter = {}
                    if "min" in price_range:
                        price_filter["$gte"] = price_range["min"]
                    if "max" in price_range:
                        price_filter["$lte"] = price_range["max"]
                    if price_filter:
                        match_stage["price.value"] = price_filter
                
                # Provider filter
                if "provider" in filters:
                    match_stage["provider"] = filters["provider"]
                
                # Available only
                if "available_only" in filters and filters["available_only"]:
                    match_stage["quantity.available.count"] = {"$gt": "0"}
            
            pipeline.append({"$match": match_stage})
            
            # Text search if query provided
            if query.strip():
                # Add text search score
                pipeline.insert(0, {
                    "$match": {
                        "$text": {"$search": query},
                        **match_stage
                    }
                })
                pipeline.append({"$addFields": {"score": {"$meta": "textScore"}}})
                pipeline.append({"$sort": {"score": {"$meta": "textScore"}}})
            else:
                # Sort by creation time if no search query
                pipeline.append({"$sort": {"createdAt": -1}})
            
            # Pagination
            pipeline.extend([
                {"$skip": skip},
                {"$limit": limit}
            ])
            
            # Populate provider information
            pipeline.append({
                "$lookup": {
                    "from": "providers",
                    "localField": "provider",
                    "foreignField": "_id",
                    "as": "provider_info"
                }
            })
            
            # Execute aggregation
            cursor = collection.aggregate(pipeline)
            results = await cursor.to_list(length=limit)
            
            return results
            
        except Exception as e:
            logger.error(f"Error searching items: {e}")
            return []
    
    async def get_item_by_id(self, item_id: str) -> Optional[Dict[str, Any]]:
        """Get a specific item by ID"""
        try:
            collection = self.client.get_collection("items")
            
            # Try to find by id field first, then by _id
            item = await collection.find_one({
                "$or": [
                    {"id": item_id},
                    {"_id": item_id}
                ],
                "isDeleted": {"$ne": True}
            })
            
            if item:
                # Populate provider information
                provider_collection = self.client.get_collection("providers")
                provider = await provider_collection.find_one({"_id": item["provider"]})
                item["provider_info"] = provider
            
            return item
            
        except Exception as e:
            logger.error(f"Error getting item by ID: {e}")
            return None
    
    # Providers collection operations
    async def search_providers(
        self,
        filters: Dict[str, Any] = None,
        limit: int = 10,
        skip: int = 0
    ) -> List[Dict[str, Any]]:
        """Search providers"""
        try:
            collection = self.client.get_collection("providers")
            
            match_stage = {
                "isDeleted": {"$ne": True},
                "isBlacklisted": {"$ne": True}
            }
            
            if filters:
                if "domain" in filters:
                    match_stage["domain"] = filters["domain"]
                
                if "city" in filters:
                    match_stage["locations.address.city"] = {
                        "$regex": filters["city"],
                        "$options": "i"
                    }
            
            cursor = collection.find(match_stage).skip(skip).limit(limit)
            results = await cursor.to_list(length=limit)
            
            return results
            
        except Exception as e:
            logger.error(f"Error searching providers: {e}")
            return []
    
    async def get_provider_by_id(self, provider_id: str) -> Optional[Dict[str, Any]]:
        """Get provider by ID"""
        try:
            collection = self.client.get_collection("providers")
            
            provider = await collection.find_one({
                "$or": [
                    {"id": provider_id},
                    {"_id": provider_id}
                ],
                "isDeleted": {"$ne": True}
            })
            
            return provider
            
        except Exception as e:
            logger.error(f"Error getting provider by ID: {e}")
            return None
    
    # Statistics and health
    async def get_total_items_count(self) -> int:
        """Get total count of items in catalog"""
        try:
            collection = self.client.get_collection("items")
            return await collection.count_documents({"isDeleted": {"$ne": True}})
        except Exception as e:
            logger.error(f"Error getting total items count: {e}")
            return 0
    
    async def get_catalog_stats(self) -> Dict[str, Any]:
        """Get catalog statistics"""
        try:
            items_collection = self.client.get_collection("items")
            providers_collection = self.client.get_collection("providers")
            
            # Count items and providers
            total_items = await items_collection.count_documents({"isDeleted": {"$ne": True}})
            total_providers = await providers_collection.count_documents({
                "isDeleted": {"$ne": True},
                "isBlacklisted": {"$ne": True}
            })
            
            # Get category distribution
            category_pipeline = [
                {"$match": {"isDeleted": {"$ne": True}}},
                {"$group": {"_id": "$category_id", "count": {"$sum": 1}}},
                {"$sort": {"count": -1}},
                {"$limit": 10}
            ]
            
            category_cursor = items_collection.aggregate(category_pipeline)
            categories = await category_cursor.to_list(length=10)
            
            return {
                "total_items": total_items,
                "total_providers": total_providers,
                "top_categories": categories,
                "database": self.client.database_name
            }
            
        except Exception as e:
            logger.error(f"Error getting catalog stats: {e}")
            return {"error": str(e)}
    
    async def test_collections(self) -> Dict[str, Any]:
        """Test collection access"""
        try:
            results = {}
            
            collections = ["items", "providers", "bpps", "customgroups", "offers"]
            
            for collection_name in collections:
                collection = self.client.get_collection(collection_name)
                count = await collection.count_documents({})
                results[collection_name] = {
                    "exists": count >= 0,
                    "count": count
                }
            
            return results
            
        except Exception as e:
            logger.error(f"Error testing collections: {e}")
            return {"error": str(e)}


# Global MongoDB client instance
_mongodb_client: Optional[MongoDBClient] = None
_mongodb_service: Optional[MongoDBService] = None


async def get_mongodb_client() -> MongoDBClient:
    """Get or create MongoDB client singleton"""
    global _mongodb_client
    
    if _mongodb_client is None:
        _mongodb_client = MongoDBClient()
        connected = await _mongodb_client.connect()
        if not connected:
            raise ConnectionError("Failed to connect to MongoDB")
    
    return _mongodb_client


async def get_mongodb_service() -> MongoDBService:
    """Get or create MongoDB service singleton"""
    global _mongodb_service
    
    if _mongodb_service is None:
        client = await get_mongodb_client()
        _mongodb_service = MongoDBService(client)
    
    return _mongodb_service


async def close_mongodb_client():
    """Close MongoDB client"""
    global _mongodb_client, _mongodb_service
    
    if _mongodb_client:
        await _mongodb_client.close()
        _mongodb_client = None
        _mongodb_service = None