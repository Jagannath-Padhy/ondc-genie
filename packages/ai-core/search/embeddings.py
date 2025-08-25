"""Gemini Embeddings Integration"""

import logging
import asyncio
from typing import List, Optional, Dict, Any
import google.generativeai as genai
import numpy as np

logger = logging.getLogger(__name__)


class GeminiEmbeddings:
    """Handles text embeddings using Google Gemini API"""
    
    def __init__(self, api_key: str = "AIzaSyAH-NuxVZR3urnG2_PZRGffQsMjTfZeAHQ"):
        """Initialize Gemini embeddings"""
        self.api_key = api_key
        
        # Configure Gemini
        genai.configure(api_key=self.api_key)
        
        # Use the embedding model
        self.model_name = "models/embedding-001"
        
        logger.info("Gemini Embeddings initialized")
    
    async def generate_embedding(self, text: str, task_type: str = "retrieval_document") -> List[float]:
        """Generate embedding for a single text"""
        try:
            # Clean and prepare text
            cleaned_text = self._clean_text(text)
            
            if not cleaned_text.strip():
                logger.warning("Empty text provided for embedding")
                return [0.0] * 768  # Return zero vector
            
            # Generate embedding using Gemini
            response = await asyncio.to_thread(
                genai.embed_content,
                model=self.model_name,
                content=cleaned_text,
                task_type=task_type
            )
            
            return response['embedding']
            
        except Exception as e:
            logger.error(f"Error generating embedding: {e}")
            # Return zero vector as fallback
            return [0.0] * 768
    
    async def generate_embeddings_batch(
        self, 
        texts: List[str], 
        task_type: str = "retrieval_document",
        batch_size: int = 10
    ) -> List[List[float]]:
        """Generate embeddings for multiple texts in batches"""
        embeddings = []
        
        try:
            # Process in batches to avoid rate limits
            for i in range(0, len(texts), batch_size):
                batch = texts[i:i + batch_size]
                batch_embeddings = []
                
                # Process each text in the batch
                for text in batch:
                    embedding = await self.generate_embedding(text, task_type)
                    batch_embeddings.append(embedding)
                
                embeddings.extend(batch_embeddings)
                
                # Add small delay between batches
                if i + batch_size < len(texts):
                    await asyncio.sleep(0.1)
                
                logger.info(f"Processed batch {i//batch_size + 1}/{(len(texts)-1)//batch_size + 1}")
        
        except Exception as e:
            logger.error(f"Error in batch embedding generation: {e}")
            # Return zero vectors as fallback
            embeddings = [[0.0] * 768 for _ in texts]
        
        return embeddings
    
    async def generate_query_embedding(self, query: str) -> List[float]:
        """Generate embedding for search queries"""
        return await self.generate_embedding(query, task_type="retrieval_query")
    
    def _clean_text(self, text: str) -> str:
        """Clean text for embedding generation"""
        if not text:
            return ""
        
        # Remove excessive whitespace
        cleaned = ' '.join(text.split())
        
        # Truncate if too long (Gemini has limits)
        max_length = 2000  # Conservative limit
        if len(cleaned) > max_length:
            cleaned = cleaned[:max_length]
            logger.warning(f"Text truncated to {max_length} characters")
        
        return cleaned
    
    def cosine_similarity(self, vec1: List[float], vec2: List[float]) -> float:
        """Calculate cosine similarity between two vectors"""
        try:
            # Convert to numpy arrays
            a = np.array(vec1)
            b = np.array(vec2)
            
            # Calculate cosine similarity
            dot_product = np.dot(a, b)
            norm_a = np.linalg.norm(a)
            norm_b = np.linalg.norm(b)
            
            if norm_a == 0 or norm_b == 0:
                return 0.0
            
            similarity = dot_product / (norm_a * norm_b)
            return float(similarity)
            
        except Exception as e:
            logger.error(f"Error calculating cosine similarity: {e}")
            return 0.0
    
    def find_most_similar(
        self, 
        query_embedding: List[float], 
        document_embeddings: List[List[float]], 
        top_k: int = 5
    ) -> List[tuple]:
        """Find most similar documents to query"""
        similarities = []
        
        for i, doc_embedding in enumerate(document_embeddings):
            similarity = self.cosine_similarity(query_embedding, doc_embedding)
            similarities.append((i, similarity))
        
        # Sort by similarity (descending)
        similarities.sort(key=lambda x: x[1], reverse=True)
        
        return similarities[:top_k]
    
    async def create_product_embedding(self, product: Dict[str, Any]) -> List[float]:
        """Create embedding for a product using all relevant fields"""
        try:
            # Combine all product information
            text_parts = []
            
            # Product name (most important)
            if product.get('name'):
                text_parts.append(product['name'])
            
            # Brand
            if product.get('brand'):
                text_parts.append(f"Brand: {product['brand']}")
            
            # Category
            if product.get('category'):
                text_parts.append(f"Category: {product['category']}")
            
            # Description
            if product.get('description'):
                # Truncate long descriptions
                desc = product['description'][:200]
                text_parts.append(desc)
            
            # Attributes (colors, sizes, etc.)
            if product.get('attributes'):
                for key, value in product['attributes'].items():
                    if isinstance(value, (str, int, float)):
                        text_parts.append(f"{key}: {value}")
            
            # Price range for context
            if product.get('price'):
                price = product['price']
                if price < 500:
                    text_parts.append("affordable budget-friendly")
                elif price < 2000:
                    text_parts.append("mid-range")
                elif price < 10000:
                    text_parts.append("premium")
                else:
                    text_parts.append("luxury high-end")
            
            # Combine all parts
            combined_text = " ".join(text_parts)
            
            # Generate embedding
            return await self.generate_embedding(combined_text)
            
        except Exception as e:
            logger.error(f"Error creating product embedding: {e}")
            return [0.0] * 768
    
    async def create_search_query_embedding(self, query: str, context: Dict[str, Any] = None) -> List[float]:
        """Create embedding for search query with optional context"""
        try:
            # Enhance query with context
            query_parts = [query]
            
            if context:
                # Add previous search context
                if context.get('last_category'):
                    query_parts.append(f"category: {context['last_category']}")
                
                # Add user preferences
                if context.get('preferred_brands'):
                    brands = ', '.join(context['preferred_brands'][:3])
                    query_parts.append(f"preferred brands: {brands}")
                
                # Add price preferences
                if context.get('price_range'):
                    price_range = context['price_range']
                    if price_range.get('max'):
                        query_parts.append(f"under {price_range['max']} rupees")
            
            enhanced_query = " ".join(query_parts)
            
            return await self.generate_query_embedding(enhanced_query)
            
        except Exception as e:
            logger.error(f"Error creating search query embedding: {e}")
            return [0.0] * 768