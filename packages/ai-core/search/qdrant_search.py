"""Qdrant Vector Search Integration for ONDC Catalog"""

import logging
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass
import os
import time

from qdrant_client import QdrantClient
from qdrant_client.models import (
    SearchRequest, Filter, FieldCondition, Range,
    MatchValue, MatchAny, HasIdCondition,
    SearchParams, QuantizationSearchParams
)
from sentence_transformers import SentenceTransformer
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

# Configuration
QDRANT_HOST = os.getenv("QDRANT_HOST", "localhost")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", "6333"))
QDRANT_COLLECTION = os.getenv("QDRANT_COLLECTION", "ondc_products")
EMBEDDING_MODEL = "sentence-transformers/all-MiniLM-L6-v2"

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
        self.embedding_model = SentenceTransformer(EMBEDDING_MODEL)
        self.collection_name = QDRANT_COLLECTION
        
        # Verify collection exists
        self._verify_collection()
        
        logger.info(f"Initialized Qdrant search for collection: {self.collection_name}")
    
    def _verify_collection(self):
        """Verify that the collection exists"""
        try:
            collections = self.client.get_collections().collections
            exists = any(c.name == self.collection_name for c in collections)
            
            if not exists:
                raise RuntimeError(f"Collection '{self.collection_name}' not found in Qdrant")
            
            # Get collection info
            info = self.client.get_collection(self.collection_name)
            logger.info(f"Collection '{self.collection_name}' has {info.points_count} points")
            
        except Exception as e:
            logger.error(f"Failed to verify Qdrant collection: {e}")
            raise
    
    def generate_embedding(self, text: str) -> List[float]:
        """Generate embedding for search query"""
        try:
            embedding = self.embedding_model.encode(
                text,
                convert_to_numpy=True,
                normalize_embeddings=True
            )
            return embedding.tolist()
        except Exception as e:
            logger.error(f"Failed to generate embedding: {e}")
            raise
    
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
        """Get collection statistics"""
        try:
            info = self.client.get_collection(self.collection_name)
            
            return {
                "collection_name": self.collection_name,
                "total_points": info.points_count,
                "vectors_count": info.vectors_count,
                "indexed_vectors_count": info.indexed_vectors_count or 0,
                "status": info.status,
                "segments_count": info.segments_count
            }
            
        except Exception as e:
            logger.error(f"Failed to get stats: {e}")
            return {"error": str(e)}