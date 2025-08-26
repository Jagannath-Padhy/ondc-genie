"""Gemini Embedding Service for High-Quality Text Embeddings"""

import logging
import asyncio
import time
import random
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import os

import google.generativeai as genai
from dotenv import load_dotenv

load_dotenv()

logger = logging.getLogger(__name__)

@dataclass
class EmbeddingUsageStats:
    """Track embedding usage for cost monitoring"""
    total_requests: int = 0
    total_tokens: int = 0
    total_cost_usd: float = 0.0
    avg_latency_ms: float = 0.0
    
class GeminiEmbeddingService:
    """High-quality text embeddings using Google's Gemini embedding models"""
    
    def __init__(self, api_key: Optional[str] = None, model_name: Optional[str] = None):
        """
        Initialize Gemini Embedding Service
        
        Args:
            api_key: Google AI API key (defaults to env var GOOGLE_AI_API_KEY)
            model_name: Embedding model name (defaults to env var or gemini-embedding-001)
        """
        self.api_key = api_key or os.getenv("GOOGLE_AI_API_KEY")
        self.model_name = model_name or os.getenv("EMBEDDING_MODEL", "gemini-embedding-001")
        self.output_dimensionality = int(os.getenv("VECTOR_DIMENSION", "768"))
        self.usage_stats = EmbeddingUsageStats()
        
        # Cost per 1K tokens (updated for gemini-embedding-001)
        self.cost_per_1k_tokens = 0.00015  # $0.15 per 1M tokens = $0.00015 per 1K tokens
        
        # Rate limiting for Tier 1 (3000 RPM)
        self.max_requests_per_minute = 2500  # Conservative limit below 3000
        self.max_requests_per_second = 40   # Prevent bursts (3000/60 = 50, using 40 for safety)
        self.request_timestamps: List[float] = []
        self.last_request_time: float = 0
        
        # Adaptive rate limiting
        self.consecutive_rate_limit_errors = 0
        self.rate_limit_backoff_factor = 1.0  # Multiplier for rate limits
        
        if not self.api_key:
            raise ValueError("Google AI API key is required. Set GOOGLE_AI_API_KEY environment variable.")
        
        # Configure the API
        genai.configure(api_key=self.api_key)
        
        # Test connection
        self._test_connection()
        
        logger.info(f"Gemini Embedding Service initialized with model: {self.model_name}")
    
    def _test_connection(self):
        """Test connection to Gemini API"""
        try:
            # Test with a simple embedding
            test_text = "test connection"
            result = genai.embed_content(
                model=f"models/{self.model_name}",
                content=test_text,
                task_type="retrieval_document"
            )
            
            if result and result.get("embedding"):
                logger.info(f"✅ Gemini API connection successful. Vector dimensions: {len(result['embedding'])}")
            else:
                raise Exception("No embedding returned from API")
                
        except Exception as e:
            logger.error(f"❌ Failed to connect to Gemini API: {e}")
            raise
    
    def _enforce_rate_limit(self):
        """Enforce adaptive rate limiting to stay within API limits"""
        now = time.time()
        
        # Apply adaptive backoff factor
        effective_rps = self.max_requests_per_second / self.rate_limit_backoff_factor
        effective_rpm = self.max_requests_per_minute / self.rate_limit_backoff_factor
        
        # Enforce per-second rate limit
        time_since_last = now - self.last_request_time
        min_interval = 1.0 / effective_rps
        if time_since_last < min_interval:
            sleep_time = min_interval - time_since_last
            time.sleep(sleep_time)
            now = time.time()
        
        # Remove requests older than 1 minute
        self.request_timestamps = [ts for ts in self.request_timestamps if now - ts < 60]
        
        # Check if we're at the per-minute rate limit
        if len(self.request_timestamps) >= effective_rpm:
            sleep_time = 60 - (now - self.request_timestamps[0])
            if sleep_time > 0:
                logger.warning(f"Rate limit reached (backoff: {self.rate_limit_backoff_factor:.2f}x). "
                             f"Waiting {sleep_time:.2f} seconds...")
                time.sleep(sleep_time)
                now = time.time()
        
        # Update timestamps
        self.request_timestamps.append(now)
        self.last_request_time = now
    
    def _estimate_tokens(self, text: str) -> int:
        """Rough estimate of token count for cost calculation"""
        # Approximate: 1 token ≈ 4 characters for English text
        return len(text) // 4
    
    def _retry_with_exponential_backoff(self, func, *args, max_retries: int = 5, **kwargs):
        """
        Execute function with exponential backoff on rate limit errors
        
        Args:
            func: Function to execute
            max_retries: Maximum number of retry attempts
            *args, **kwargs: Arguments to pass to the function
        
        Returns:
            Result of the function call
        """
        base_delay = 1.0  # Start with 1 second
        max_delay = 60.0  # Cap at 60 seconds
        
        for attempt in range(max_retries):
            try:
                result = func(*args, **kwargs)
                # Reset consecutive errors on success
                if self.consecutive_rate_limit_errors > 0:
                    self.consecutive_rate_limit_errors = 0
                    # Gradually reduce backoff factor on success
                    self.rate_limit_backoff_factor = max(1.0, self.rate_limit_backoff_factor * 0.9)
                return result
            except Exception as e:
                error_str = str(e)
                
                # Check if it's a rate limit error
                if "429" in error_str or "quota" in error_str.lower() or "rate" in error_str.lower():
                    # Increase consecutive rate limit error count
                    self.consecutive_rate_limit_errors += 1
                    
                    # Adjust backoff factor if we're hitting limits frequently
                    if self.consecutive_rate_limit_errors > 3:
                        self.rate_limit_backoff_factor = min(self.rate_limit_backoff_factor * 1.5, 10.0)
                        logger.warning(f"Adjusting rate limit backoff to {self.rate_limit_backoff_factor:.2f}x")
                    
                    if attempt == max_retries - 1:
                        # Last attempt failed
                        raise
                    
                    # Calculate delay with exponential backoff and jitter
                    delay = min(base_delay * (2 ** attempt), max_delay)
                    jitter = random.uniform(0, delay * 0.1)  # Add up to 10% jitter
                    total_delay = delay + jitter
                    
                    logger.warning(f"Rate limit hit (attempt {attempt + 1}/{max_retries}). "
                                 f"Waiting {total_delay:.2f} seconds before retry...")
                    time.sleep(total_delay)
                else:
                    # Not a rate limit error, propagate immediately
                    raise
    
    def generate_embedding(self, text: str, task_type: str = "retrieval_document") -> List[float]:
        """
        Generate embedding for a single text
        
        Args:
            text: Text to embed
            task_type: Type of task (retrieval_document, retrieval_query, etc.)
        
        Returns:
            List of floats representing the embedding vector (3072 dimensions)
        """
        if not text or not text.strip():
            raise ValueError("Text cannot be empty")
        
        start_time = time.time()
        
        try:
            # Enforce rate limiting
            self._enforce_rate_limit()
            
            # Define embedding function for retry wrapper
            def _embed():
                # Handle different models differently
                if "gemini-embedding" in self.model_name:
                    # For gemini-embedding-001, use output_dimensionality
                    return genai.embed_content(
                        model=f"models/{self.model_name}",
                        content=text.strip(),
                        task_type=task_type,
                        output_dimensionality=self.output_dimensionality
                    )
                else:
                    # For other models, no output_dimensionality param
                    return genai.embed_content(
                        model=f"models/{self.model_name}",
                        content=text.strip(),
                        task_type=task_type
                    )
            
            # Generate embedding with retry logic
            result = self._retry_with_exponential_backoff(_embed)
            
            if not result or not result.get("embedding"):
                raise Exception("No embedding returned from Gemini API")
            
            embedding = result["embedding"]
            
            # Update usage statistics
            tokens = self._estimate_tokens(text)
            latency = (time.time() - start_time) * 1000
            cost = (tokens / 1000) * self.cost_per_1k_tokens
            
            self.usage_stats.total_requests += 1
            self.usage_stats.total_tokens += tokens
            self.usage_stats.total_cost_usd += cost
            self.usage_stats.avg_latency_ms = (
                (self.usage_stats.avg_latency_ms * (self.usage_stats.total_requests - 1) + latency) / 
                self.usage_stats.total_requests
            )
            
            return embedding
            
        except Exception as e:
            logger.error(f"Failed to generate embedding for text (length: {len(text)}): {e}")
            raise
    
    async def generate_embeddings_batch(
        self, 
        texts: List[str], 
        task_type: str = "retrieval_document",
        batch_size: int = 100
    ) -> List[List[float]]:
        """
        Generate embeddings for multiple texts in batches
        
        Args:
            texts: List of texts to embed
            task_type: Type of task
            batch_size: Number of texts to process in each batch
        
        Returns:
            List of embedding vectors
        """
        if not texts:
            return []
        
        logger.info(f"🚀 Generating embeddings for {len(texts)} texts in batches of {batch_size}")
        
        all_embeddings = []
        
        for i in range(0, len(texts), batch_size):
            batch = texts[i:i + batch_size]
            batch_embeddings = []
            
            logger.info(f"📦 Processing batch {i//batch_size + 1}/{(len(texts) + batch_size - 1)//batch_size}")
            
            for text in batch:
                try:
                    embedding = self.generate_embedding(text, task_type)
                    batch_embeddings.append(embedding)
                except Exception as e:
                    logger.error(f"Failed to generate embedding for batch item: {e}")
                    # Add zero vector as fallback
                    batch_embeddings.append([0.0] * 3072)
            
            all_embeddings.extend(batch_embeddings)
        
        logger.info(f"✅ Generated {len(all_embeddings)} embeddings successfully")
        return all_embeddings
    
    def generate_query_embedding(self, query: str) -> List[float]:
        """Generate embedding for search queries (optimized task type)"""
        return self.generate_embedding(query, task_type="retrieval_query")
    
    def generate_batch_embeddings(self, texts: List[str], task_type: str = "retrieval_document") -> List[List[float]]:
        """
        Generate embeddings for multiple texts in a single API call
        
        Args:
            texts: List of texts to embed (max 250 texts, 20k tokens total)
            task_type: Type of task (retrieval_document, retrieval_query, etc.)
        
        Returns:
            List of embedding vectors
        """
        if not texts:
            return []
        
        # Gemini API limits: max 250 texts per request
        if len(texts) > 250:
            raise ValueError(f"Too many texts: {len(texts)}. Maximum is 250 per request.")
        
        start_time = time.time()
        
        try:
            # Enforce rate limiting
            self._enforce_rate_limit()
            
            # Process texts individually since the API doesn't support true batch embedding
            embeddings = []
            
            for i, text in enumerate(texts):
                try:
                    # Define embedding function for retry wrapper
                    def _embed_single():
                        if "gemini-embedding" in self.model_name:
                            return genai.embed_content(
                                model=f"models/{self.model_name}",
                                content=text.strip(),
                                task_type=task_type,
                                output_dimensionality=self.output_dimensionality
                            )
                        else:
                            return genai.embed_content(
                                model=f"models/{self.model_name}",
                                content=text.strip(),
                                task_type=task_type
                            )
                    
                    # Generate embedding with retry logic
                    result = self._retry_with_exponential_backoff(_embed_single)
                    
                    if not result or not result.get("embedding"):
                        raise Exception(f"No embedding returned for text {i}")
                    
                    embeddings.append(result["embedding"])
                    
                except Exception as e:
                    logger.error(f"Failed to embed text {i}: {e}")
                    raise
            
            # Update usage statistics
            total_tokens = sum(self._estimate_tokens(text) for text in texts)
            latency = (time.time() - start_time) * 1000
            cost = (total_tokens / 1000) * self.cost_per_1k_tokens
            
            self.usage_stats.total_requests += 1
            self.usage_stats.total_tokens += total_tokens
            self.usage_stats.total_cost_usd += cost
            self.usage_stats.avg_latency_ms = (
                (self.usage_stats.avg_latency_ms * (self.usage_stats.total_requests - 1) + latency) / 
                self.usage_stats.total_requests
            )
            
            logger.info(f"Generated {len(embeddings)} embeddings in batch (latency: {latency:.2f}ms)")
            return embeddings
            
        except Exception as e:
            logger.error(f"Failed to generate batch embeddings for {len(texts)} texts: {e}")
            raise
    
    def get_usage_stats(self) -> Dict[str, Any]:
        """Get current usage statistics for cost monitoring"""
        return {
            "model": self.model_name,
            "total_requests": self.usage_stats.total_requests,
            "total_tokens": self.usage_stats.total_tokens,
            "estimated_cost_usd": round(self.usage_stats.total_cost_usd, 4),
            "avg_latency_ms": round(self.usage_stats.avg_latency_ms, 2),
            "cost_per_1k_tokens": self.cost_per_1k_tokens,
            "rate_limit_rpm": self.max_requests_per_minute
        }
    
    def get_embedding_dimensions(self) -> int:
        """Get the number of dimensions in the embedding vectors"""
        return self.output_dimensionality  # Return configured dimensions
    
    def reset_usage_stats(self):
        """Reset usage statistics (useful for testing or periodic resets)"""
        self.usage_stats = EmbeddingUsageStats()
        logger.info("Usage statistics reset")