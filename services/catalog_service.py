"""Catalog Service for Product Search and Management"""

import logging
import json
from typing import List, Dict, Any, Optional
from datetime import datetime

try:
    from ..mcp_server.models import Product, SearchQuery, SearchResult
    from ..vector_store.search import VectorSearch
    from ..vector_store.qdrant_search import QdrantVectorSearch, SearchFilters
    from ..utils.mongodb_client import get_mongodb_service, MongoDBService
    from ..models.ondc_models import (
        ONDCItem, ONDCProvider, ItemSearchResult, CatalogSearchResult,
        mongodb_doc_to_item, mongodb_doc_to_provider, item_to_search_format
    )
except ImportError:
    # For direct execution
    from mcp_server.models import Product, SearchQuery, SearchResult
    from vector_store.search import VectorSearch
    from vector_store.qdrant_search import QdrantVectorSearch, SearchFilters
    from utils.mongodb_client import get_mongodb_service, MongoDBService
    from models.ondc_models import (
        ONDCItem, ONDCProvider, ItemSearchResult, CatalogSearchResult,
        mongodb_doc_to_item, mongodb_doc_to_provider, item_to_search_format
    )

logger = logging.getLogger(__name__)


class CatalogService:
    """Service for managing product catalog and search"""
    
    def __init__(self):
        """Initialize catalog service"""
        self.vector_search = VectorSearch()
        self.qdrant_search: Optional[QdrantVectorSearch] = None
        self.products_cache = {}  # Simple in-memory cache
        self.mongodb_service: Optional[MongoDBService] = None
        self.use_qdrant = False  # Flag to use Qdrant when available
        
        logger.info("Catalog Service initialized")
    
    async def initialize(self):
        """Initialize the catalog service"""
        try:
            # Initialize vector search
            await self.vector_search.initialize()
            
            # Try to initialize Qdrant
            try:
                self.qdrant_search = QdrantVectorSearch()
                self.use_qdrant = True
                logger.info("✅ Qdrant vector search initialized")
            except Exception as qdrant_error:
                logger.warning(f"Qdrant not available, using ChromaDB: {qdrant_error}")
                self.use_qdrant = False
            
            # Initialize MongoDB service
            try:
                self.mongodb_service = await get_mongodb_service()
                logger.info("✅ MongoDB service connected")
                
                # Only sync to ChromaDB if Qdrant is not available
                if not self.use_qdrant:
                    await self._sync_mongodb_to_vector_store()
                
            except Exception as mongo_error:
                logger.warning(f"MongoDB connection failed, falling back to sample data: {mongo_error}")
                # Load sample products as fallback
                await self._load_sample_products()
            
            logger.info("✅ Catalog Service initialized successfully")
            logger.info(f"   Using: {'Qdrant' if self.use_qdrant else 'ChromaDB'} for vector search")
            
        except Exception as e:
            logger.error(f"Error initializing catalog service: {e}")
            raise
    
    async def search_products(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        use_hybrid: bool = True,
        context: Optional[Dict[str, Any]] = None
    ) -> SearchResult:
        """Search products using natural language query"""
        try:
            start_time = datetime.now()
            
            # If Qdrant is available, use it for search
            if self.use_qdrant and self.qdrant_search:
                return await self._search_qdrant(query, filters, limit, context)
            
            # If MongoDB is available, use it for search
            if self.mongodb_service:
                return await self._search_mongodb(query, filters, limit, context)
            
            # Fallback to vector search only
            # Parse and enhance query
            enhanced_query = self._enhance_query(query)
            
            # Parse filters from query if not provided
            if not filters:
                filters = self._extract_filters_from_query(query)
            
            # Perform search
            if use_hybrid:
                search_results = await self.vector_search.hybrid_search(
                    enhanced_query, filters, limit, context
                )
            else:
                search_results = await self.vector_search.search(
                    enhanced_query, filters, limit, context
                )
            
            # Convert to Product objects
            products = []
            for result in search_results:
                product = await self._result_to_product(result)
                if product:
                    products.append(product)
            
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            
            return SearchResult(
                products=products,
                total_count=len(products),
                query=query,
                filters=filters or {}
            )
            
        except Exception as e:
            logger.error(f"Error searching products: {e}")
            return SearchResult(
                products=[],
                total_count=0,
                query=query,
                filters=filters or {}
            )
    
    async def get_product(self, product_id: str) -> Optional[Product]:
        """Get a specific product by ID"""
        try:
            # Check cache first
            if product_id in self.products_cache:
                return self.products_cache[product_id]
            
            # If MongoDB is available, search there first
            if self.mongodb_service:
                item_doc = await self.mongodb_service.get_item_by_id(product_id)
                if item_doc:
                    item = mongodb_doc_to_item(item_doc)
                    provider = None
                    if item_doc.get("provider_info"):
                        provider = mongodb_doc_to_provider(item_doc["provider_info"])
                    
                    product = await self._ondc_item_to_product(item, provider)
                    if product:
                        self.products_cache[product_id] = product
                    return product
            
            # Fallback to vector store search
            results = await self.vector_search.search(
                f"product_id:{product_id}", 
                filters={"product_id": product_id}, 
                limit=1
            )
            
            if results:
                product = await self._result_to_product(results[0])
                if product:
                    self.products_cache[product_id] = product
                return product
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting product {product_id}: {e}")
            return None
    
    async def add_product(self, product_data: Dict[str, Any]) -> bool:
        """Add a new product to the catalog"""
        try:
            # Create Product object
            product = Product(**product_data)
            
            # Add to vector store
            success = await self.vector_search.add_product(product.model_dump())
            
            if success:
                # Update cache
                self.products_cache[product.id] = product
                logger.info(f"Added product: {product.name}")
            
            return success
            
        except Exception as e:
            logger.error(f"Error adding product: {e}")
            return False
    
    async def update_product(self, product_data: Dict[str, Any]) -> bool:
        """Update an existing product"""
        try:
            product = Product(**product_data)
            
            # Update in vector store
            success = await self.vector_search.update_product(product.model_dump())
            
            if success:
                # Update cache
                self.products_cache[product.id] = product
                logger.info(f"Updated product: {product.name}")
            
            return success
            
        except Exception as e:
            logger.error(f"Error updating product: {e}")
            return False
    
    async def delete_product(self, product_id: str) -> bool:
        """Delete a product from the catalog"""
        try:
            # Delete from vector store
            success = await self.vector_search.delete_product(product_id)
            
            if success:
                # Remove from cache
                if product_id in self.products_cache:
                    del self.products_cache[product_id]
                logger.info(f"Deleted product: {product_id}")
            
            return success
            
        except Exception as e:
            logger.error(f"Error deleting product {product_id}: {e}")
            return False
    
    async def get_categories(self) -> List[str]:
        """Get list of available categories"""
        try:
            if self.mongodb_service:
                stats = await self.mongodb_service.get_catalog_stats()
                categories = [cat["_id"] for cat in stats.get("top_categories", []) if cat["_id"]]
                if categories:
                    return categories
            
            # Fallback to static categories
            return [
                "Electronics", "Fashion", "Home & Kitchen", "Books",
                "Sports & Outdoors", "Health & Beauty", "Automotive",
                "Toys & Games", "Grocery & Food", "Office Products"
            ]
        except Exception as e:
            logger.error(f"Error getting categories: {e}")
            return []
    
    async def get_brands(self, category: Optional[str] = None) -> List[str]:
        """Get list of available brands"""
        try:
            if self.mongodb_service:
                # Get brands from providers
                providers = await self.mongodb_service.search_providers(limit=50)
                brands = []
                for provider in providers:
                    if provider.get("descriptor", {}).get("name"):
                        brands.append(provider["descriptor"]["name"])
                
                if brands:
                    return list(set(brands))  # Remove duplicates
            
            # Fallback to static brands
            return [
                "Samsung", "Apple", "Nike", "Adidas", "Sony",
                "LG", "Dell", "HP", "Canon", "Nikon"
            ]
        except Exception as e:
            logger.error(f"Error getting brands: {e}")
            return []
    
    async def get_trending_products(self, limit: int = 10) -> List[Product]:
        """Get trending products (mock implementation)"""
        try:
            # For POC, return random products
            results = await self.vector_search.search("", limit=limit)
            products = []
            
            for result in results:
                product = await self._result_to_product(result)
                if product:
                    products.append(product)
            
            return products
            
        except Exception as e:
            logger.error(f"Error getting trending products: {e}")
            return []
    
    async def get_recommendations(
        self,
        product_id: Optional[str] = None,
        user_history: Optional[List[str]] = None,
        limit: int = 10
    ) -> List[Product]:
        """Get product recommendations"""
        try:
            if product_id:
                # Similar products recommendation
                product = await self.get_product(product_id)
                if product:
                    query = f"{product.name} {product.category} {product.brand}"
                    results = await self.vector_search.search(query, limit=limit + 1)
                    # Remove the original product from results
                    results = [r for r in results if r.get("id") != product_id]
                else:
                    results = []
            elif user_history:
                # Recommendation based on user history
                # For POC, use the last viewed product's category
                last_product = await self.get_product(user_history[-1])
                if last_product:
                    results = await self.vector_search.search(
                        f"category:{last_product.category}",
                        filters={"category": last_product.category},
                        limit=limit
                    )
                else:
                    results = await self.get_trending_products(limit)
                    return results
            else:
                # Default recommendations (trending)
                return await self.get_trending_products(limit)
            
            # Convert to Product objects
            products = []
            for result in results[:limit]:
                product = await self._result_to_product(result)
                if product:
                    products.append(product)
            
            return products
            
        except Exception as e:
            logger.error(f"Error getting recommendations: {e}")
            return []
    
    def _enhance_query(self, query: str) -> str:
        """Enhance query with synonyms and expansions"""
        query_lower = query.lower()
        
        # Simple synonym expansion
        synonyms = {
            "phone": "mobile smartphone",
            "laptop": "notebook computer",
            "shirt": "t-shirt tee top",
            "shoes": "footwear sneakers",
            "cheap": "affordable budget low price",
            "expensive": "premium luxury high-end"
        }
        
        enhanced_parts = [query]
        
        for word, expansion in synonyms.items():
            if word in query_lower:
                enhanced_parts.append(expansion)
        
        return " ".join(enhanced_parts)
    
    def _extract_filters_from_query(self, query: str) -> Dict[str, Any]:
        """Extract filters from natural language query"""
        filters = {}
        query_lower = query.lower()
        
        # Price filters
        if "under" in query_lower or "below" in query_lower:
            # Extract price: "under 1000", "below 5000"
            import re
            price_match = re.search(r'(?:under|below)\s*(\d+)', query_lower)
            if price_match:
                max_price = int(price_match.group(1))
                filters["price_range"] = {"max": max_price}
        
        elif "above" in query_lower or "over" in query_lower:
            # Extract price: "above 1000", "over 5000"
            import re
            price_match = re.search(r'(?:above|over)\s*(\d+)', query_lower)
            if price_match:
                min_price = int(price_match.group(1))
                filters["price_range"] = {"min": min_price}
        
        # Brand filters
        known_brands = ["nike", "adidas", "samsung", "apple", "sony", "lg"]
        for brand in known_brands:
            if brand in query_lower:
                filters["brand"] = brand.title()
                break
        
        # Category filters (basic)
        category_keywords = {
            "electronics": ["phone", "mobile", "laptop", "computer", "tv", "camera"],
            "fashion": ["shirt", "shoes", "dress", "jeans", "jacket"],
            "home": ["kitchen", "furniture", "decor", "appliance"],
            "sports": ["sports", "fitness", "gym", "outdoor"]
        }
        
        for category, keywords in category_keywords.items():
            if any(keyword in query_lower for keyword in keywords):
                filters["category"] = category.title()
                break
        
        return filters
    
    async def _result_to_product(self, result: Dict[str, Any]) -> Optional[Product]:
        """Convert search result to Product object"""
        try:
            # Get basic product data from result metadata
            product_data = {
                "id": result.get("id", ""),
                "name": result.get("name", ""),
                "description": result.get("document", ""),
                "price": result.get("price", 0.0),
                "currency": "INR",
                "category": result.get("category", ""),
                "brand": result.get("brand", ""),
                "seller_id": result.get("seller_id", "seller_1"),
                "available": result.get("available", True),
                "stock_quantity": 10,  # Mock stock
                "images": [f"https://example.com/images/{result.get('id', 'default')}.jpg"]
            }
            
            return Product(**product_data)
            
        except Exception as e:
            logger.error(f"Error converting result to product: {e}")
            return None
    
    async def _search_mongodb(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None
    ) -> SearchResult:
        """Search using MongoDB directly"""
        try:
            start_time = datetime.now()
            
            # Convert filters to MongoDB format
            mongodb_filters = self._convert_filters_to_mongodb(filters or {})
            
            # Search items in MongoDB
            item_docs = await self.mongodb_service.search_items(
                query=query,
                filters=mongodb_filters,
                limit=limit,
                skip=0
            )
            
            products = []
            for item_doc in item_docs:
                try:
                    # Convert MongoDB document to ONDC item
                    item = mongodb_doc_to_item(item_doc)
                    
                    # Get provider info if available
                    provider = None
                    if item_doc.get("provider_info"):
                        provider = mongodb_doc_to_provider(item_doc["provider_info"][0])
                    
                    # Convert to Product model
                    product = await self._ondc_item_to_product(item, provider)
                    if product:
                        products.append(product)
                        
                except Exception as item_error:
                    logger.warning(f"Error processing item {item_doc.get('_id')}: {item_error}")
                    continue
            
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            
            return SearchResult(
                products=products,
                total_count=len(products),
                query=query,
                filters=filters or {}
            )
            
        except Exception as e:
            logger.error(f"Error searching MongoDB: {e}")
            return SearchResult(
                products=[],
                total_count=0,
                query=query,
                filters=filters or {}
            )
    
    async def _search_qdrant(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None
    ) -> SearchResult:
        """Search using Qdrant vector database"""
        try:
            start_time = datetime.now()
            
            # Convert filters to Qdrant format
            search_filters = SearchFilters()
            if filters:
                # Price range
                if "price_range" in filters:
                    price_range = filters["price_range"]
                    search_filters.price_min = price_range.get("min")
                    search_filters.price_max = price_range.get("max")
                
                # Category filter
                if "category" in filters:
                    search_filters.categories = [filters["category"]]
                
                # Brand/Provider filter
                if "brand" in filters:
                    search_filters.provider_ids = [filters["brand"]]
                
                # Availability filter
                if "available_only" in filters:
                    search_filters.available_only = filters["available_only"]
            
            # Perform search
            results, metrics = await self.qdrant_search.search(
                query=query,
                filters=search_filters,
                limit=limit,
                score_threshold=0.5  # Adjust based on testing
            )
            
            # Convert results to Product objects
            products = []
            for result in results:
                try:
                    product = Product(
                        id=str(result.get("item_id", "")),
                        name=result.get("name", ""),
                        description=f"Score: {result.get('score', 0):.2f}",  # Include relevance score
                        price=result.get("price", 0.0),
                        currency=result.get("currency", "INR"),
                        category=result.get("category", ""),
                        brand=result.get("provider_name", ""),
                        seller_id=result.get("provider_id", ""),
                        available=result.get("available", True),
                        stock_quantity=10,  # Default
                        images=result.get("images", []),
                        attributes={
                            "cod_available": result.get("cod_available", False),
                            "returnable": result.get("returnable", False),
                            "relevance_score": result.get("score", 0)
                        }
                    )
                    products.append(product)
                except Exception as e:
                    logger.warning(f"Error converting Qdrant result to product: {e}")
            
            execution_time = (datetime.now() - start_time).total_seconds() * 1000
            
            logger.info(f"Qdrant search completed: {len(products)} results in {execution_time:.2f}ms")
            
            return SearchResult(
                products=products,
                total_count=len(products),
                query=query,
                filters=filters or {},
                metadata={
                    "search_time_ms": metrics.get("search_time_ms", execution_time),
                    "search_engine": "qdrant"
                }
            )
            
        except Exception as e:
            logger.error(f"Error searching Qdrant: {e}")
            # Fallback to MongoDB if Qdrant fails
            if self.mongodb_service:
                logger.info("Falling back to MongoDB search")
                return await self._search_mongodb(query, filters, limit, context)
            
            return SearchResult(
                products=[],
                total_count=0,
                query=query,
                filters=filters or {}
            )
    
    async def _ondc_item_to_product(self, item: ONDCItem, provider: Optional[ONDCProvider] = None) -> Optional[Product]:
        """Convert ONDC item to Product model"""
        try:
            product_data = {
                "id": item.itemId or item.id or "",
                "name": item.descriptor.name if item.descriptor else "",
                "description": item.descriptor.long_desc if item.descriptor else "",
                "price": float(item.price.value) if item.price and item.price.value else 0.0,
                "currency": item.price.currency if item.price else "INR",
                "category": item.category_id or "General",
                "brand": provider.descriptor.name if provider and provider.descriptor else "Unknown",
                "seller_id": str(item.provider) if item.provider else "unknown",
                "available": True,
                "stock_quantity": 10,  # Default stock
                "images": item.descriptor.images if item.descriptor else [],
                "attributes": item.attributes or {}
            }
            
            # Handle stock quantity from ONDC quantity
            if item.quantity and item.quantity.available and item.quantity.available.count:
                try:
                    stock = int(item.quantity.available.count)
                    product_data["stock_quantity"] = stock
                    product_data["available"] = stock > 0
                except (ValueError, TypeError):
                    pass
            
            return Product(**product_data)
            
        except Exception as e:
            logger.error(f"Error converting ONDC item to product: {e}")
            return None
    
    def _convert_filters_to_mongodb(self, filters: Dict[str, Any]) -> Dict[str, Any]:
        """Convert search filters to MongoDB query format"""
        mongodb_filters = {}
        
        # Price range filter
        if "price_range" in filters:
            price_range = filters["price_range"]
            mongodb_filters["price_range"] = price_range
        
        # Category filter
        if "category" in filters:
            mongodb_filters["category_id"] = filters["category"]
        
        # Provider/brand filter
        if "brand" in filters:
            mongodb_filters["provider"] = filters["brand"]
        
        # Available only
        if "available_only" in filters:
            mongodb_filters["available_only"] = filters["available_only"]
        
        return mongodb_filters
    
    async def _sync_mongodb_to_vector_store(self):
        """Sync MongoDB data to vector store for hybrid search"""
        try:
            logger.info("Starting MongoDB to vector store sync...")
            
            # Get items from MongoDB
            items = await self.mongodb_service.search_items(limit=100)  # Limit for initial sync
            
            sync_count = 0
            for item_doc in items:
                try:
                    item = mongodb_doc_to_item(item_doc)
                    provider = None
                    
                    if item_doc.get("provider_info"):
                        provider = mongodb_doc_to_provider(item_doc["provider_info"][0])
                    
                    # Convert to search format
                    search_doc = item_to_search_format(item, provider)
                    
                    # Add to vector store
                    await self.vector_search.add_product(search_doc)
                    sync_count += 1
                    
                except Exception as item_error:
                    logger.warning(f"Error syncing item {item_doc.get('_id')}: {item_error}")
                    continue
            
            logger.info(f"Synced {sync_count} items from MongoDB to vector store")
            
        except Exception as e:
            logger.error(f"Error syncing MongoDB to vector store: {e}")
    
    async def _load_sample_products(self):
        """Load sample products for POC"""
        try:
            sample_products = [
                {
                    "id": "prod_001",
                    "name": "Nike Air Max Running Shoes",
                    "description": "Premium running shoes with air cushioning technology. Perfect for daily runs and workouts.",
                    "price": 8999.0,
                    "category": "Sports",
                    "brand": "Nike",
                    "seller_id": "seller_sports_1",
                    "attributes": {"color": "black", "size": "9", "material": "synthetic"},
                    "available": True,
                    "stock_quantity": 25
                },
                {
                    "id": "prod_002",
                    "name": "Samsung Galaxy S23 Smartphone",
                    "description": "Latest Android smartphone with 128GB storage, triple camera setup and 5G connectivity.",
                    "price": 74999.0,
                    "category": "Electronics",
                    "brand": "Samsung",
                    "seller_id": "seller_electronics_1",
                    "attributes": {"storage": "128GB", "color": "black", "ram": "8GB"},
                    "available": True,
                    "stock_quantity": 15
                },
                {
                    "id": "prod_003",
                    "name": "Adidas Red T-Shirt",
                    "description": "Comfortable cotton t-shirt for casual wear. Available in multiple sizes.",
                    "price": 1299.0,
                    "category": "Fashion",
                    "brand": "Adidas",
                    "seller_id": "seller_fashion_1",
                    "attributes": {"color": "red", "size": "L", "material": "cotton"},
                    "available": True,
                    "stock_quantity": 50
                },
                {
                    "id": "prod_004",
                    "name": "Peter England Blue Formal Shirt",
                    "description": "Professional formal shirt perfect for office wear. Wrinkle-resistant fabric.",
                    "price": 1899.0,
                    "category": "Fashion",
                    "brand": "Peter England",
                    "seller_id": "seller_fashion_2",
                    "attributes": {"color": "blue", "size": "M", "type": "formal"},
                    "available": True,
                    "stock_quantity": 30
                },
                {
                    "id": "prod_005",
                    "name": "Apple MacBook Air M2",
                    "description": "Ultra-thin laptop with M2 chip, 13-inch display, perfect for professionals and students.",
                    "price": 114900.0,
                    "category": "Electronics",
                    "brand": "Apple",
                    "seller_id": "seller_electronics_2",
                    "attributes": {"ram": "8GB", "storage": "256GB", "color": "silver"},
                    "available": True,
                    "stock_quantity": 8
                }
            ]
            
            # Add sample products to vector store
            count = await self.vector_search.add_products_batch(sample_products)
            logger.info(f"Loaded {count} sample products")
            
        except Exception as e:
            logger.error(f"Error loading sample products: {e}")
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get catalog statistics"""
        try:
            stats = {"cached_products": len(self.products_cache)}
            
            # Get Qdrant stats if available
            if self.use_qdrant and self.qdrant_search:
                qdrant_stats = self.qdrant_search.get_stats()
                stats.update({
                    "total_products": qdrant_stats.get("total_points", 0),
                    "indexed_vectors": qdrant_stats.get("indexed_vectors_count", 0),
                    "vector_engine": "qdrant",
                    "data_source": "qdrant"
                })
            
            # Get MongoDB stats if available
            if self.mongodb_service:
                mongodb_stats = await self.mongodb_service.get_catalog_stats()
                stats.update({
                    "total_products": mongodb_stats.get("total_items", 0),
                    "total_providers": mongodb_stats.get("total_providers", 0),
                    "database": mongodb_stats.get("database", "unknown"),
                    "data_source": "qdrant+mongodb" if self.use_qdrant else "mongodb"
                })
            elif not self.use_qdrant:
                # Fallback to vector search stats
                vector_stats = await self.vector_search.get_collection_stats()
                stats.update({
                    "total_products": vector_stats.get("total_products", 0),
                    "data_source": "chromadb"
                })
            
            stats.update({
                "available_categories": len(await self.get_categories()),
                "available_brands": len(await self.get_brands())
            })
            
            return stats
            
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            return {"error": str(e)}
    
    async def close(self):
        """Close catalog service"""
        await self.vector_search.close()
        self.products_cache.clear()
        
        # MongoDB service is managed globally, don't close here
        self.mongodb_service = None
        
        logger.info("Catalog Service closed")