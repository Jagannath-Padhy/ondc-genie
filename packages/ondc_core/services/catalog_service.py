"""Catalog Service for Product Search and Management"""

import logging
import json
from typing import List, Dict, Any, Optional
from datetime import datetime

from packages.ondc_core.models import Product, SearchQuery, SearchResult, HumanReadableProduct, HumanReadableSearchResult
from packages.ai_core.search import QdrantVectorSearch, SearchFilters
from packages.shared.database import get_mongodb_service, MongoDBService
from packages.ondc_core.models import (
    ONDCItem, ONDCProvider, ItemSearchResult, CatalogSearchResult,
    mongodb_doc_to_item, mongodb_doc_to_provider, item_to_search_format
)

logger = logging.getLogger(__name__)


class CatalogService:
    """Service for managing product catalog and search"""
    
    def __init__(self):
        """Initialize catalog service"""
        self.qdrant_search: QdrantVectorSearch = None
        self.products_cache = {}  # Simple in-memory cache
        self.mongodb_service: Optional[MongoDBService] = None
        
        logger.info("Catalog Service initialized")
    
    async def initialize(self):
        """Initialize the catalog service"""
        try:
            # Initialize Qdrant (required - fail fast if not available)
            self.qdrant_search = QdrantVectorSearch()
            logger.info("✅ Qdrant vector search initialized")
            
            # Initialize MongoDB service (required)
            self.mongodb_service = await get_mongodb_service()
            logger.info("✅ MongoDB service connected")
            
            logger.info("✅ Catalog Service initialized successfully")
            logger.info("   Using: Qdrant for vector search")
            
        except Exception as e:
            logger.error(f"Error initializing catalog service: {e}")
            logger.error("Required services (Qdrant + MongoDB) must be available")
            raise
    
    async def search_products_readable(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None
    ) -> HumanReadableSearchResult:
        """Search products and return human-readable results"""
        try:
            # Get regular search results
            search_result = await self.search_products(query, filters, limit, context)
            
            # Convert to human-readable format
            readable_products = []
            for product in search_result.products:
                readable_product = self._format_product_for_human_reading(product)
                readable_products.append(readable_product)
            
            # Create summary text
            summary_text = self._create_search_summary(query, search_result.total_count, filters)
            
            return HumanReadableSearchResult(
                readable_products=readable_products,
                total_count=search_result.total_count,
                query=query,
                summary_text=summary_text,
                filters=filters or {}
            )
            
        except Exception as e:
            logger.error(f"Error in readable search: {e}")
            return HumanReadableSearchResult(
                readable_products=[],
                total_count=0,
                query=query,
                summary_text=f"❌ Search failed: {str(e)}",
                filters=filters or {}
            )

    async def search_products(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None
    ) -> SearchResult:
        """Search products using Qdrant vector search"""
        try:
            # Primary search using Qdrant
            if self.qdrant_search:
                return await self._search_qdrant(query, filters, limit, context)
            
            # Fallback to MongoDB direct search if vector search fails
            if self.mongodb_service:
                return await self._search_mongodb(query, filters, limit, context)
            
            # Return empty results if no search method available
            return SearchResult(
                products=[],
                total_count=0,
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
            
            return None
            
        except Exception as e:
            logger.error(f"Error getting product {product_id}: {e}")
            return None
    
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
        """Get trending products"""
        try:
            # Use MongoDB to get recent popular products
            if self.mongodb_service:
                items = await self.mongodb_service.search_items(limit=limit, skip=0)
                products = []
                
                for item_doc in items:
                    try:
                        item = mongodb_doc_to_item(item_doc)
                        provider = None
                        if item_doc.get("provider_info"):
                            provider = mongodb_doc_to_provider(item_doc["provider_info"][0])
                        
                        product = await self._ondc_item_to_product(item, provider)
                        if product:
                            products.append(product)
                    except Exception as item_error:
                        continue
                
                return products
            
            return []
            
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
                # Similar products recommendation using Qdrant
                product = await self.get_product(product_id)
                if product and self.qdrant_search:
                    # Use Qdrant to find similar products
                    similar_products = await self.qdrant_search.get_similar_products(
                        int(product_id.replace('prod_', ''), 16) if product_id.startswith('prod_') else hash(product_id) % (2**31),
                        limit=limit,
                        exclude_self=True
                    )
                    # Convert Qdrant results to Product objects
                    products = []
                    for result in similar_products:
                        product_data = {
                            "id": result.get("original_id", result.get("id", "")),
                            "name": result.get("name", ""),
                            "description": result.get("description", ""),
                            "price": result.get("price", 0.0),
                            "category": result.get("category", ""),
                            "brand": result.get("brand", ""),
                            "seller_id": result.get("provider_id", ""),
                            "available": result.get("available", True),
                            "stock_quantity": result.get("stock_quantity", 0),
                            "images": []
                        }
                        try:
                            products.append(Product(**product_data))
                        except:
                            continue
                    return products
                else:
                    return await self.get_trending_products(limit)
            elif user_history:
                # Use trending products for now
                return await self.get_trending_products(limit)
            else:
                # Default recommendations (trending)
                return await self.get_trending_products(limit)
            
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
            logger.info("🔄 Starting FULL MongoDB to vector store sync...")
            
            # Get total count first
            total_count = await self.mongodb_service.get_total_items_count()
            logger.info(f"📊 Found {total_count} total items in MongoDB")
            
            # Process in large batches for full sync
            batch_size = 1000
            total_synced = 0
            
            for offset in range(0, total_count, batch_size):
                logger.info(f"🔄 Processing batch: {offset + 1}-{min(offset + batch_size, total_count)}")
                
                # Get batch of items from MongoDB
                items = await self.mongodb_service.search_items(
                    limit=batch_size, 
                    skip=offset
                )
                
                if not items:
                    break
                
                # Convert items to search format
                products_batch = []
                for item_doc in items:
                    try:
                        item = mongodb_doc_to_item(item_doc)
                        provider = None
                        
                        if item_doc.get("provider_info"):
                            provider = mongodb_doc_to_provider(item_doc["provider_info"][0])
                        
                        # Convert to search format WITH original document
                        search_doc = item_to_search_format(
                            item, 
                            provider,
                            original_doc=item_doc  # Pass complete MongoDB document
                        )
                        products_batch.append(search_doc)
                        
                    except Exception as item_error:
                        logger.warning(f"Error converting item {item_doc.get('_id')}: {item_error}")
                        continue
                
                if products_batch:
                    # Add to Qdrant vector store
                    batch_added = await self.qdrant_search.add_products_batch(products_batch)
                    logger.info(f"✅ Added {batch_added} products to Qdrant")
                    total_synced += batch_added
                
                logger.info(f"📈 Progress: {total_synced}/{total_count} items synced")
            
            logger.info(f"🎉 Successfully synced {total_synced} items from MongoDB to Qdrant")
            
        except Exception as e:
            logger.error(f"Error syncing MongoDB to vector store: {e}")
    
    async def refresh_vector_store_with_enhanced_payload(self):
        """Clear and re-ingest vector store with enhanced payload data"""
        try:
            logger.info("🔄 Starting enhanced payload refresh...")
            
            # Try to clear existing collection, but don't fail if it doesn't work
            try:
                cleared = await self.qdrant_search.clear_collection()
                if cleared:
                    logger.info("✅ Collection cleared successfully")
                else:
                    logger.warning("⚠️ Could not clear collection, will overwrite existing data")
            except Exception as clear_error:
                logger.warning(f"⚠️ Clear collection failed: {clear_error}, will overwrite existing data")
            
            logger.info("🔄 Starting re-ingestion with enhanced payload...")
            
            # Re-run full sync with enhanced payload (will overwrite existing data)
            await self._sync_mongodb_to_vector_store()
            
            logger.info("🎉 Enhanced payload refresh completed successfully!")
            
        except Exception as e:
            logger.error(f"Error during enhanced payload refresh: {e}")
            raise
    
    async def get_stats(self) -> Dict[str, Any]:
        """Get catalog statistics"""
        try:
            stats = {"cached_products": len(self.products_cache)}
            
            # Get Qdrant stats
            if self.qdrant_search:
                qdrant_stats = self.qdrant_search.get_stats()
                stats.update({
                    "vector_products": qdrant_stats.get("total_points", 0),
                    "indexed_vectors": qdrant_stats.get("indexed_vectors_count", 0),
                    "vector_engine": "qdrant"
                })
            
            # Get MongoDB stats
            if self.mongodb_service:
                mongodb_stats = await self.mongodb_service.get_catalog_stats()
                stats.update({
                    "total_products": mongodb_stats.get("total_items", 0),
                    "total_providers": mongodb_stats.get("total_providers", 0),
                    "database": mongodb_stats.get("database", "unknown")
                })
            
            stats.update({
                "available_categories": len(await self.get_categories()),
                "available_brands": len(await self.get_brands()),
                "data_source": "qdrant+mongodb"
            })
            
            return stats
            
        except Exception as e:
            logger.error(f"Error getting stats: {e}")
            return {"error": str(e)}
    
    async def close(self):
        """Close catalog service"""
        self.products_cache.clear()
        
        # MongoDB service is managed globally, don't close here
        self.mongodb_service = None
        
        logger.info("Catalog Service closed")
    
    def _format_product_for_human_reading(self, product: Product) -> HumanReadableProduct:
        """Convert a Product to human-readable format"""
        try:
            # Create display text with emoji formatting
            brand_text = f" by {product.brand}" if product.brand and product.brand.lower() != "unknown" else ""
            display_text = f"🛍️ **{product.name}**{brand_text}"
            
            # Format price with currency symbol
            currency_symbol = "₹" if product.currency == "INR" else product.currency + " "
            price_text = f"💰 Price: {currency_symbol}{product.price:,.0f}"
            
            # Availability status
            if product.available and product.stock_quantity > 0:
                availability_text = f"📦 Available (Stock: {product.stock_quantity})"
            elif product.available:
                availability_text = "📦 Available"
            else:
                availability_text = "❌ Out of Stock"
            
            # Category info
            category_text = f"📁 Category: {product.category}"
            
            # Description (truncated if too long)
            description = product.description or "No description available"
            if len(description) > 200:
                description = description[:197] + "..."
            description_text = f"📝 {description}"
            
            return HumanReadableProduct(
                id=product.id,
                display_text=display_text,
                price_text=price_text,
                availability_text=availability_text,
                category_text=category_text,
                description_text=description_text,
                raw_data=product
            )
            
        except Exception as e:
            logger.error(f"Error formatting product {product.id}: {e}")
            # Return minimal readable format on error
            return HumanReadableProduct(
                id=product.id,
                display_text=f"🛍️ **{product.name}**",
                price_text=f"💰 {product.currency} {product.price}",
                availability_text="📦 Check availability",
                category_text=f"📁 {product.category}",
                description_text="📝 Product information available",
                raw_data=product
            )
    
    def _create_search_summary(self, query: str, total_count: int, filters: Optional[Dict[str, Any]]) -> str:
        """Create a human-readable search summary"""
        try:
            # Base summary
            if total_count == 0:
                summary = f"🔍 No products found for '{query}'"
            elif total_count == 1:
                summary = f"🔍 Found 1 product for '{query}'"
            else:
                summary = f"🔍 Found {total_count} products for '{query}'"
            
            # Add filter information if any
            if filters:
                filter_parts = []
                if "price_range" in filters:
                    price_range = filters["price_range"]
                    if "min" in price_range and "max" in price_range:
                        filter_parts.append(f"₹{price_range['min']}-{price_range['max']}")
                    elif "min" in price_range:
                        filter_parts.append(f"₹{price_range['min']}+")
                    elif "max" in price_range:
                        filter_parts.append(f"under ₹{price_range['max']}")
                
                if "category" in filters:
                    filter_parts.append(f"in {filters['category']}")
                
                if "brand" in filters:
                    filter_parts.append(f"from {filters['brand']}")
                
                if filter_parts:
                    summary += f" ({', '.join(filter_parts)})"
            
            return summary
            
        except Exception as e:
            logger.error(f"Error creating search summary: {e}")
            return f"🔍 Search results for '{query}'"