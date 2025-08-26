"""Qdrant Vector Search Integration for ONDC Catalog"""

import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
import os
import time
import asyncio

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Filter, FieldCondition, Range,
    MatchValue, MatchAny, HasIdCondition
)
from dotenv import load_dotenv

# Import embedding services
from packages.ai_core.embeddings import GeminiEmbeddingService
from packages.shared.config.production import get_config

load_dotenv()

logger = logging.getLogger(__name__)

# Configuration
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "ondc_products")

# Get vector configuration
config = get_config()
VECTOR_DIMENSION = config.vector.vector_dimension  # 3072 for Gemini
EMBEDDING_MODEL = config.vector.embedding_model    # gemini-embedding-001

@dataclass
class SearchFilters:
    """Search filters for hybrid search"""
    price_min: Optional[float] = None
    price_max: Optional[float] = None
    categories: Optional[List[str]] = None
    provider_ids: Optional[List[str]] = None
    available_only: bool = True
    cod_only: bool = False
    returnable_only: bool = False

class QdrantVectorSearch:
    """Qdrant-based vector search for ONDC catalog"""
    
    def __init__(self):
        self.client = QdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
        self.embedding_service = GeminiEmbeddingService()
        self.collection_name = QDRANT_COLLECTION
        
        # Verify collection exists (will create if needed)
        self._verify_collection()
        
        logger.info(f"Initialized Qdrant search with Gemini embeddings")
        logger.info(f"Collection: {self.collection_name}")
        logger.info(f"Model: {EMBEDDING_MODEL}")
        logger.info(f"Dimensions: {VECTOR_DIMENSION}")
    
    def _verify_collection(self):
        """Verify that the collection exists, create if needed"""
        try:
            collections = self.client.get_collections().collections
            exists = any(c.name == self.collection_name for c in collections)
            
            if not exists:
                logger.info(f"Collection '{self.collection_name}' not found. Creating with {VECTOR_DIMENSION} dimensions...")
                self._create_collection_sync()
                logger.info(f"✅ Created collection '{self.collection_name}' with {VECTOR_DIMENSION} dimensions")
            else:
                # Verify dimensions match
                try:
                    info = self.client.get_collection(self.collection_name)
                    existing_dims = info.config.params.vectors.size
                    
                    if existing_dims != VECTOR_DIMENSION:
                        logger.warning(f"⚠️ Collection has {existing_dims} dimensions, need {VECTOR_DIMENSION}")
                        logger.info("🔄 Will need to recreate collection for dimension compatibility")
                    else:
                        logger.info(f"✅ Collection '{self.collection_name}' has {info.points_count} points")
                        
                except Exception as info_error:
                    logger.warning(f"Could not verify collection dimensions: {info_error}")
                    # Use HTTP API fallback
                    self._check_collection_via_http_sync()
            
        except Exception as e:
            logger.error(f"Failed to verify Qdrant collection: {e}")
            raise
    
    def _create_collection_sync(self):
        """Create a new collection with proper configuration"""
        from qdrant_client.models import VectorParams, Distance
        
        try:
            self.client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=VECTOR_DIMENSION,
                    distance=Distance.COSINE  # Good for text embeddings
                )
            )
            logger.info(f"Created Qdrant collection: {self.collection_name}")
        except Exception as e:
            logger.error(f"Failed to create collection: {e}")
            raise
    
    async def _create_collection(self):
        """Create a new collection with proper configuration (async version)"""
        self._create_collection_sync()
    
    def _check_collection_via_http_sync(self):
        """Fallback HTTP check for collection stats"""
        try:
            import requests
            response = requests.get(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{self.collection_name}")
            if response.status_code == 200:
                data = response.json()
                result = data.get("result", {})
                points_count = result.get("points_count", 0)
                
                # Check vector config
                vector_config = result.get("config", {}).get("params", {}).get("vectors", {})
                if isinstance(vector_config, dict):
                    size = vector_config.get("size", 0)
                    logger.info(f"Collection has {points_count} points with {size}D vectors (via HTTP)")
                    
                    if size != 0 and size != VECTOR_DIMENSION:
                        logger.warning(f"⚠️ Dimension mismatch: found {size}, need {VECTOR_DIMENSION}")
                else:
                    logger.info(f"Collection has {points_count} points (via HTTP API)")
            else:
                logger.warning(f"HTTP API check failed: {response.status_code}")
        except Exception as e:
            logger.warning(f"HTTP API fallback failed: {e}")
    
    async def _check_collection_via_http(self):
        """Async version of HTTP check"""
        self._check_collection_via_http_sync()
    
    def generate_embedding(self, text: str) -> List[float]:
        """Generate embedding for search query using Gemini"""
        try:
            return self.embedding_service.generate_query_embedding(text)
        except Exception as e:
            logger.error(f"Failed to generate embedding: {e}")
            raise
    
    def get_embedding_stats(self) -> Dict[str, Any]:
        """Get embedding service usage statistics"""
        return self.embedding_service.get_usage_stats()
    
    def build_filter(self, filters: SearchFilters) -> Optional[Filter]:
        """Build Qdrant filter from search filters"""
        conditions = []
        
        # Price range filter
        if filters.price_min is not None or filters.price_max is not None:
            price_range = Range(
                gte=filters.price_min,
                lte=filters.price_max
            )
            conditions.append(FieldCondition(
                key="price",
                range=price_range
            ))
        
        # Category filter
        if filters.categories:
            conditions.append(FieldCondition(
                key="category",
                match=MatchAny(any=filters.categories)
            ))
        
        # Provider filter
        if filters.provider_ids:
            conditions.append(FieldCondition(
                key="provider_id",
                match=MatchAny(any=filters.provider_ids)
            ))
        
        # Availability filter
        if filters.available_only:
            conditions.append(FieldCondition(
                key="available",
                match=MatchValue(value=True)
            ))
        
        # COD filter
        if filters.cod_only:
            conditions.append(FieldCondition(
                key="cod_available",
                match=MatchValue(value=True)
            ))
        
        # Returnable filter
        if filters.returnable_only:
            conditions.append(FieldCondition(
                key="returnable",
                match=MatchValue(value=True)
            ))
        
        if conditions:
            return Filter(must=conditions)
        
        return None
    
    async def search(
        self,
        query: str,
        filters: Optional[SearchFilters] = None,
        limit: int = 10,
        offset: int = 0,
        score_threshold: float = 0.7
    ) -> Tuple[List[Dict[str, Any]], Dict[str, Any]]:
        """Perform vector search with optional filters"""
        start_time = time.time()
        
        try:
            # Generate query embedding
            query_vector = self.generate_embedding(query)
            
            # Build filter
            search_filter = None
            if filters:
                search_filter = self.build_filter(filters)
            
            # Perform search
            search_result = self.client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                query_filter=search_filter,
                limit=limit,
                offset=offset,
                score_threshold=score_threshold,
                with_payload=True,
                with_vectors=False  # Don't return vectors to save bandwidth
            )
            
            # Process results
            results = []
            for hit in search_result:
                result = {
                    "id": hit.id,
                    "score": hit.score,
                    **hit.payload
                }
                results.append(result)
            
            # Calculate metrics
            search_time = time.time() - start_time
            
            metrics = {
                "query": query,
                "total_results": len(results),
                "search_time_ms": search_time * 1000,
                "filters_applied": filters is not None,
                "score_threshold": score_threshold
            }
            
            return results, metrics
            
        except Exception as e:
            logger.error(f"Search failed: {e}")
            raise
    
    async def get_similar_products(
        self,
        product_id: int,
        limit: int = 10,
        exclude_self: bool = True
    ) -> List[Dict[str, Any]]:
        """Find similar products based on vector similarity"""
        try:
            # Get the product's vector
            product_data = self.client.retrieve(
                collection_name=self.collection_name,
                ids=[product_id],
                with_vectors=True
            )
            
            if not product_data:
                logger.warning(f"Product {product_id} not found")
                return []
            
            product_vector = product_data[0].vector
            
            # Search for similar products
            search_filter = None
            if exclude_self:
                search_filter = Filter(
                    must_not=[HasIdCondition(has_id=[product_id])]
                )
            
            similar = self.client.search(
                collection_name=self.collection_name,
                query_vector=product_vector,
                query_filter=search_filter,
                limit=limit,
                with_payload=True,
                with_vectors=False
            )
            
            results = []
            for hit in similar:
                result = {
                    "id": hit.id,
                    "similarity_score": hit.score,
                    **hit.payload
                }
                results.append(result)
            
            return results
            
        except Exception as e:
            logger.error(f"Failed to find similar products: {e}")
            raise
    
    async def get_recommendations(
        self,
        user_query_history: List[str],
        viewed_product_ids: List[int],
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Get personalized recommendations based on user history"""
        try:
            # Combine query history into a single text
            combined_query = " ".join(user_query_history[-5:])  # Last 5 queries
            
            # Generate embedding for combined query
            if combined_query:
                query_vector = self.generate_embedding(combined_query)
            else:
                # Use average of viewed products
                if not viewed_product_ids:
                    return []
                
                # Get vectors of viewed products
                viewed_products = self.client.retrieve(
                    collection_name=self.collection_name,
                    ids=viewed_product_ids[-5:],  # Last 5 viewed
                    with_vectors=True
                )
                
                if not viewed_products:
                    return []
                
                # Average the vectors
                import numpy as np
                vectors = [p.vector for p in viewed_products]
                query_vector = np.mean(vectors, axis=0).tolist()
            
            # Exclude already viewed products
            search_filter = Filter(
                must_not=[HasIdCondition(has_id=viewed_product_ids)]
            )
            
            # Search for recommendations
            recommendations = self.client.search(
                collection_name=self.collection_name,
                query_vector=query_vector,
                query_filter=search_filter,
                limit=limit,
                with_payload=True,
                with_vectors=False
            )
            
            results = []
            for hit in recommendations:
                result = {
                    "id": hit.id,
                    "relevance_score": hit.score,
                    **hit.payload
                }
                results.append(result)
            
            return results
            
        except Exception as e:
            logger.error(f"Failed to get recommendations: {e}")
            raise
    
    def get_stats(self) -> Dict[str, Any]:
        """Get collection statistics using HTTP API fallback"""
        try:
            # Try using HTTP API directly to avoid Pydantic validation issues
            import requests
            response = requests.get(f"http://{QDRANT_HOST}:{QDRANT_PORT}/collections/{self.collection_name}")
            
            if response.status_code == 200:
                data = response.json()
                result = data.get("result", {})
                
                return {
                    "collection_name": self.collection_name,
                    "total_points": result.get("points_count", 0),
                    "indexed_vectors_count": result.get("indexed_vectors_count", 0),
                    "status": result.get("status", "unknown"),
                    "segments_count": result.get("segments_count", 0)
                }
            else:
                raise Exception(f"HTTP request failed: {response.status_code}")
            
        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            return {
                "collection_name": self.collection_name,
                "total_points": 0,
                "error": str(e)
            }
    
    async def add_products_batch(self, products: List[Dict[str, Any]], batch_size: int = 20) -> int:
        """Add multiple products to Qdrant in batches using batch embeddings"""
        from qdrant_client.models import PointStruct, Batch
        
        total_added = 0
        
        try:
            for i in range(0, len(products), batch_size):
                batch = products[i:i + batch_size]
                
                # Prepare texts and payloads for batch processing
                search_texts = []
                payloads = []
                product_ids = []
                
                for j, product in enumerate(batch):
                    try:
                        # Generate search text for embedding
                        search_text = self._create_product_search_text(product)
                        search_texts.append(search_text)
                        
                        # Prepare payload
                        import json
                        complete_payload = json.loads(json.dumps(product, default=str))
                        
                        # Ensure key fields are at top level with proper types
                        complete_payload.update({
                            "name": product.get("name", ""),
                            "price": float(product.get("price", 0)),
                            "category": product.get("category", ""),
                            "brand": product.get("brand", ""),
                            "available": product.get("available", True),
                            "original_id": product.get("id", "")
                        })
                        
                        payloads.append(complete_payload)
                        product_ids.append(product.get("id", f"product_{i + j}"))
                        
                    except Exception as product_error:
                        logger.error(f"Error preparing product {product.get('id')}: {product_error}")
                        continue
                
                if search_texts:
                    try:
                        # Generate embeddings for all texts in batch
                        embeddings = self.embedding_service.generate_batch_embeddings(
                            search_texts, 
                            task_type="retrieval_document"
                        )
                        
                        # Create points for Qdrant
                        points = []
                        for idx, (embedding, payload, product_id) in enumerate(zip(embeddings, payloads, product_ids)):
                            point = PointStruct(
                                id=hash(product_id) % (2**31),  # Convert to int ID
                                vector=embedding,
                                payload=payload
                            )
                            points.append(point)
                        
                        if points:
                            # Upload batch to Qdrant
                            operation_result = self.client.upsert(
                                collection_name=self.collection_name,
                                points=points
                            )
                            
                            total_added += len(points)
                            logger.info(f"Added batch {i//batch_size + 1}: {len(points)} products (Total: {total_added})")
                    
                    except Exception as batch_error:
                        logger.error(f"Error processing batch embeddings: {batch_error}")
                        # Fall back to individual processing if batch fails
                        for j, (text, payload, product_id) in enumerate(zip(search_texts, payloads, product_ids)):
                            try:
                                embedding = self.embedding_service.generate_embedding(text, task_type="retrieval_document")
                                point = PointStruct(
                                    id=hash(product_id) % (2**31),
                                    vector=embedding,
                                    payload=payload
                                )
                                
                                self.client.upsert(
                                    collection_name=self.collection_name,
                                    points=[point]
                                )
                                total_added += 1
                                
                            except Exception as single_error:
                                logger.error(f"Error processing individual product {product_id}: {single_error}")
                                continue
        
        except Exception as e:
            logger.error(f"Error in batch product addition: {e}")
        
        logger.info(f"✅ Successfully added {total_added} products to Qdrant")
        return total_added
    
    async def _ensure_collection_exists(self):
        """Ensure collection exists, create if needed"""
        try:
            # Check if collection exists
            collections = self.client.get_collections().collections
            exists = any(c.name == self.collection_name for c in collections)
            
            if not exists:
                logger.info(f"Creating collection '{self.collection_name}' with {VECTOR_DIMENSION} dimensions...")
                self._create_collection_sync()
                logger.info(f"✅ Created collection '{self.collection_name}'")
            else:
                logger.info(f"✅ Collection '{self.collection_name}' already exists")
        except Exception as e:
            logger.error(f"Failed to ensure collection exists: {e}")
            raise

    async def clear_collection(self) -> bool:
        """Clear all data from the collection for re-ingestion"""
        try:
            # Delete the collection
            self.client.delete_collection(self.collection_name)
            logger.info(f"🗑️ Deleted collection: {self.collection_name}")
            
            # Recreate the collection
            await self._ensure_collection_exists()
            logger.info(f"🆕 Recreated collection: {self.collection_name}")
            
            return True
            
        except Exception as e:
            logger.error(f"Failed to clear collection: {e}")
            return False
    
    def _create_product_search_text(self, product: Dict[str, Any]) -> str:
        """Create searchable text from product data"""
        text_parts = []
        
        # Add all searchable fields
        for field in ["name", "description", "short_description", "brand", "category"]:
            if product.get(field):
                text_parts.append(str(product[field]))
        
        # Add attributes if available
        if product.get("attributes"):
            for key, value in product["attributes"].items():
                if isinstance(value, (str, int, float)):
                    text_parts.append(f"{key} {value}")
        
        # Extract additional searchable content from original document
        if product.get("_original_doc"):
            orig_doc = product["_original_doc"]
            
            # Add tags if available
            if orig_doc.get("tags"):
                for tag in orig_doc.get("tags", []):
                    if isinstance(tag, dict) and tag.get("display"):
                        text_parts.append(tag["display"])
                    elif isinstance(tag, str):
                        text_parts.append(tag)
            
            # Add additional descriptors from ONDC fields
            if orig_doc.get("descriptor"):
                desc = orig_doc["descriptor"]
                for field in ["symbol", "manufacturer", "model"]:
                    if desc.get(field):
                        text_parts.append(str(desc[field]))
        
        return " ".join(text_parts)