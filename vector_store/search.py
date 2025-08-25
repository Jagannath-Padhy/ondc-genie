"""Vector Search Implementation using ChromaDB"""

import logging
import asyncio
from typing import List, Dict, Any, Optional, Tuple
import chromadb
from chromadb.config import Settings
import uuid

from .embeddings import GeminiEmbeddings

logger = logging.getLogger(__name__)


class VectorSearch:
    """Vector search implementation using ChromaDB and Gemini embeddings"""
    
    def __init__(self, persist_directory: str = "./chroma_db"):
        """Initialize vector search"""
        self.persist_directory = persist_directory
        self.embeddings = GeminiEmbeddings()
        self.client = None
        self.collection = None
        self.collection_name = "ondc_products"
        
        logger.info("Vector Search initialized")
    
    async def initialize(self):
        """Initialize ChromaDB client and collection"""
        try:
            # Initialize ChromaDB client
            self.client = chromadb.PersistentClient(
                path=self.persist_directory,
                settings=Settings(
                    anonymized_telemetry=False,
                    allow_reset=True
                )
            )
            
            # Get or create collection
            try:
                self.collection = self.client.get_collection(
                    name=self.collection_name,
                    embedding_function=None  # We'll provide embeddings manually
                )
                logger.info(f"Loaded existing collection: {self.collection_name}")
            except:
                self.collection = self.client.create_collection(
                    name=self.collection_name,
                    embedding_function=None,
                    metadata={"description": "ONDC product catalog"}
                )
                logger.info(f"Created new collection: {self.collection_name}")
            
            logger.info("✅ Vector search initialized successfully")
            
        except Exception as e:
            logger.error(f"Error initializing vector search: {e}")
            raise
    
    async def add_product(self, product: Dict[str, Any]) -> bool:
        """Add a single product to the vector store"""
        try:
            # Generate embedding
            embedding = await self.embeddings.create_product_embedding(product)
            
            # Prepare metadata
            metadata = {
                "product_id": product["id"],
                "name": product["name"],
                "category": product.get("category", ""),
                "brand": product.get("brand", ""),
                "price": float(product.get("price", 0)),
                "seller_id": product.get("seller_id", ""),
                "available": product.get("available", True)
            }
            
            # Add to collection
            self.collection.add(
                ids=[product["id"]],
                embeddings=[embedding],
                metadatas=[metadata],
                documents=[self._create_document_text(product)]
            )
            
            return True
            
        except Exception as e:
            logger.error(f"Error adding product to vector store: {e}")
            return False
    
    async def add_products_batch(self, products: List[Dict[str, Any]], batch_size: int = 50) -> int:
        """Add multiple products to the vector store in batches"""
        added_count = 0
        
        try:
            for i in range(0, len(products), batch_size):
                batch = products[i:i + batch_size]
                
                # Generate embeddings for batch
                batch_embeddings = []
                batch_ids = []
                batch_metadatas = []
                batch_documents = []
                
                for product in batch:
                    try:
                        embedding = await self.embeddings.create_product_embedding(product)
                        
                        metadata = {
                            "product_id": product["id"],
                            "name": product["name"],
                            "category": product.get("category", ""),
                            "brand": product.get("brand", ""),
                            "price": float(product.get("price", 0)),
                            "seller_id": product.get("seller_id", ""),
                            "available": product.get("available", True)
                        }
                        
                        batch_embeddings.append(embedding)
                        batch_ids.append(product["id"])
                        batch_metadatas.append(metadata)
                        batch_documents.append(self._create_document_text(product))
                        
                    except Exception as e:
                        logger.error(f"Error processing product {product.get('id', 'unknown')}: {e}")
                        continue
                
                # Add batch to collection
                if batch_embeddings:
                    self.collection.add(
                        ids=batch_ids,
                        embeddings=batch_embeddings,
                        metadatas=batch_metadatas,
                        documents=batch_documents
                    )
                    added_count += len(batch_embeddings)
                
                logger.info(f"Added batch {i//batch_size + 1}, total products: {added_count}")
                
                # Small delay between batches
                await asyncio.sleep(0.1)
        
        except Exception as e:
            logger.error(f"Error in batch product addition: {e}")
        
        logger.info(f"Successfully added {added_count} products to vector store")
        return added_count
    
    async def search(
        self, 
        query: str, 
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None
    ) -> List[Dict[str, Any]]:
        """Search for products using vector similarity"""
        try:
            # Generate query embedding
            query_embedding = await self.embeddings.create_search_query_embedding(query, context)
            
            # Prepare ChromaDB filters
            chroma_filters = self._prepare_chroma_filters(filters)
            
            # Search
            results = self.collection.query(
                query_embeddings=[query_embedding],
                n_results=min(limit, 100),  # ChromaDB limit
                where=chroma_filters if chroma_filters else None,
                include=["metadatas", "documents", "distances"]
            )
            
            # Format results
            formatted_results = []
            
            if results["metadatas"] and results["metadatas"][0]:
                metadatas = results["metadatas"][0]
                documents = results["documents"][0] if results["documents"] else []
                distances = results["distances"][0] if results["distances"] else []
                
                for i, metadata in enumerate(metadatas):
                    # Convert distance to similarity score (0-1)
                    distance = distances[i] if i < len(distances) else 1.0
                    similarity_score = max(0, 1 - distance)
                    
                    result = {
                        "id": metadata["product_id"],
                        "name": metadata["name"],
                        "category": metadata["category"],
                        "brand": metadata["brand"],
                        "price": metadata["price"],
                        "seller_id": metadata["seller_id"],
                        "available": metadata["available"],
                        "similarity_score": similarity_score,
                        "document": documents[i] if i < len(documents) else ""
                    }
                    formatted_results.append(result)
            
            return formatted_results
            
        except Exception as e:
            logger.error(f"Error in vector search: {e}")
            return []
    
    async def hybrid_search(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10,
        context: Optional[Dict[str, Any]] = None,
        vector_weight: float = 0.7
    ) -> List[Dict[str, Any]]:
        """Combine vector search with keyword search"""
        try:
            # Vector search
            vector_results = await self.search(query, filters, limit * 2, context)
            
            # Keyword search (simple implementation using document text)
            keyword_results = await self._keyword_search(query, filters, limit * 2)
            
            # Merge results
            merged_results = self._merge_search_results(
                vector_results, 
                keyword_results, 
                vector_weight,
                limit
            )
            
            return merged_results
            
        except Exception as e:
            logger.error(f"Error in hybrid search: {e}")
            return await self.search(query, filters, limit, context)  # Fallback to vector search
    
    async def _keyword_search(
        self,
        query: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """Simple keyword search using ChromaDB's document search"""
        try:
            chroma_filters = self._prepare_chroma_filters(filters)
            
            # Search using document text
            results = self.collection.query(
                query_texts=[query],
                n_results=limit,
                where=chroma_filters if chroma_filters else None,
                include=["metadatas", "documents", "distances"]
            )
            
            # Format results
            formatted_results = []
            
            if results["metadatas"] and results["metadatas"][0]:
                metadatas = results["metadatas"][0]
                documents = results["documents"][0] if results["documents"] else []
                distances = results["distances"][0] if results["distances"] else []
                
                for i, metadata in enumerate(metadatas):
                    distance = distances[i] if i < len(distances) else 1.0
                    keyword_score = max(0, 1 - distance)
                    
                    result = {
                        "id": metadata["product_id"],
                        "name": metadata["name"],
                        "category": metadata["category"],
                        "brand": metadata["brand"],
                        "price": metadata["price"],
                        "seller_id": metadata["seller_id"],
                        "available": metadata["available"],
                        "keyword_score": keyword_score,
                        "document": documents[i] if i < len(documents) else ""
                    }
                    formatted_results.append(result)
            
            return formatted_results
            
        except Exception as e:
            logger.error(f"Error in keyword search: {e}")
            return []
    
    def _merge_search_results(
        self,
        vector_results: List[Dict[str, Any]],
        keyword_results: List[Dict[str, Any]],
        vector_weight: float,
        limit: int
    ) -> List[Dict[str, Any]]:
        """Merge vector and keyword search results"""
        # Create combined results dictionary
        combined = {}
        
        # Add vector results
        for result in vector_results:
            product_id = result["id"]
            combined[product_id] = result.copy()
            combined[product_id]["vector_score"] = result.get("similarity_score", 0)
            combined[product_id]["keyword_score"] = 0
        
        # Add keyword results
        for result in keyword_results:
            product_id = result["id"]
            if product_id in combined:
                combined[product_id]["keyword_score"] = result.get("keyword_score", 0)
            else:
                combined[product_id] = result.copy()
                combined[product_id]["vector_score"] = 0
                combined[product_id]["keyword_score"] = result.get("keyword_score", 0)
        
        # Calculate combined scores
        for product_id, result in combined.items():
            vector_score = result.get("vector_score", 0)
            keyword_score = result.get("keyword_score", 0)
            
            combined_score = (
                vector_weight * vector_score + 
                (1 - vector_weight) * keyword_score
            )
            
            result["combined_score"] = combined_score
        
        # Sort by combined score and return top results
        sorted_results = sorted(
            combined.values(),
            key=lambda x: x["combined_score"],
            reverse=True
        )
        
        return sorted_results[:limit]
    
    def _prepare_chroma_filters(self, filters: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Convert generic filters to ChromaDB format"""
        if not filters:
            return None
        
        chroma_filters = {}
        
        # Category filter
        if "category" in filters:
            chroma_filters["category"] = {"$eq": filters["category"]}
        
        # Brand filter
        if "brand" in filters:
            chroma_filters["brand"] = {"$eq": filters["brand"]}
        
        # Price range filter
        if "price_range" in filters:
            price_range = filters["price_range"]
            price_filter = {}
            
            if "min" in price_range:
                price_filter["$gte"] = price_range["min"]
            if "max" in price_range:
                price_filter["$lte"] = price_range["max"]
            
            if price_filter:
                chroma_filters["price"] = price_filter
        
        # Availability filter
        if "available" in filters:
            chroma_filters["available"] = {"$eq": filters["available"]}
        
        # Seller filter
        if "seller_id" in filters:
            chroma_filters["seller_id"] = {"$eq": filters["seller_id"]}
        
        return chroma_filters if chroma_filters else None
    
    def _create_document_text(self, product: Dict[str, Any]) -> str:
        """Create searchable document text from product"""
        text_parts = []
        
        # Add all searchable fields
        if product.get("name"):
            text_parts.append(product["name"])
        
        if product.get("description"):
            text_parts.append(product["description"])
        
        if product.get("brand"):
            text_parts.append(product["brand"])
        
        if product.get("category"):
            text_parts.append(product["category"])
        
        # Add attributes
        if product.get("attributes"):
            for key, value in product["attributes"].items():
                if isinstance(value, (str, int, float)):
                    text_parts.append(f"{key} {value}")
        
        return " ".join(text_parts)
    
    async def get_collection_stats(self) -> Dict[str, Any]:
        """Get statistics about the collection"""
        try:
            count = self.collection.count()
            
            return {
                "total_products": count,
                "collection_name": self.collection_name
            }
            
        except Exception as e:
            logger.error(f"Error getting collection stats: {e}")
            return {"total_products": 0, "collection_name": self.collection_name}
    
    async def delete_product(self, product_id: str) -> bool:
        """Delete a product from the vector store"""
        try:
            self.collection.delete(ids=[product_id])
            return True
        except Exception as e:
            logger.error(f"Error deleting product {product_id}: {e}")
            return False
    
    async def update_product(self, product: Dict[str, Any]) -> bool:
        """Update a product in the vector store"""
        try:
            # Delete old version
            await self.delete_product(product["id"])
            
            # Add new version
            return await self.add_product(product)
            
        except Exception as e:
            logger.error(f"Error updating product {product.get('id')}: {e}")
            return False
    
    async def close(self):
        """Cleanup resources"""
        # ChromaDB doesn't need explicit cleanup
        logger.info("Vector search closed")