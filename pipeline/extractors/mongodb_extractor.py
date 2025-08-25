"""Production MongoDB extractor with advanced features"""

import asyncio
import logging
from typing import Dict, Any, List, Optional, AsyncIterator, Callable
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorCollection
from pymongo.errors import ServerSelectionTimeoutError, ConnectionFailure, PyMongoError
from pymongo import ReadPreference
from bson import ObjectId
import time
from dataclasses import dataclass
from datetime import datetime

from ..utils.resilience import (
    CircuitBreaker, CircuitBreakerConfig, RetryConfig, 
    with_retry_and_circuit_breaker, RateLimiter, timeout_context
)
from ..utils.monitoring import StructuredLogger, MetricsCollector

logger = StructuredLogger(__name__)

@dataclass
class ExtractionMetrics:
    """Metrics for extraction operations"""
    total_documents_processed: int = 0
    successful_extractions: int = 0
    failed_extractions: int = 0
    total_batches: int = 0
    processing_time_seconds: float = 0
    average_batch_size: float = 0
    documents_per_second: float = 0
    
    def update_batch_completion(self, batch_size: int, processing_time: float, success: bool):
        """Update metrics after batch completion"""
        self.total_batches += 1
        self.processing_time_seconds += processing_time
        
        if success:
            self.successful_extractions += 1
            self.total_documents_processed += batch_size
        else:
            self.failed_extractions += 1
        
        # Recalculate derived metrics
        if self.total_batches > 0:
            self.average_batch_size = self.total_documents_processed / max(self.successful_extractions, 1)
        
        if self.processing_time_seconds > 0:
            self.documents_per_second = self.total_documents_processed / self.processing_time_seconds
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert metrics to dictionary"""
        return {
            "total_documents_processed": self.total_documents_processed,
            "successful_extractions": self.successful_extractions,
            "failed_extractions": self.failed_extractions,
            "total_batches": self.total_batches,
            "processing_time_seconds": self.processing_time_seconds,
            "average_batch_size": self.average_batch_size,
            "documents_per_second": self.documents_per_second,
            "success_rate": self.successful_extractions / max(self.total_batches, 1)
        }

class ProductionMongoDBExtractor:
    """Production-ready MongoDB extractor with resilience and monitoring"""
    
    def __init__(self, config: Dict[str, Any]):
        self.config = config
        self.connection_string = config["database"]["connection_string"]
        self.database_name = config["database"]["database_name"]
        self.batch_size = config["processing"]["batch_size"]
        
        # Connection management
        self.client: Optional[AsyncIOMotorClient] = None
        self.database: Optional[AsyncIOMotorDatabase] = None
        self._connection_pool_size = config["database"]["max_pool_size"]
        
        # Resilience components
        self._circuit_breaker = CircuitBreaker(
            "mongodb_extractor",
            CircuitBreakerConfig(
                failure_threshold=config["retry"]["circuit_breaker_failure_threshold"],
                reset_timeout=config["retry"]["circuit_breaker_reset_timeout"]
            )
        )
        
        self._retry_config = RetryConfig(
            max_retries=config["retry"]["max_retries"],
            base_delay=config["retry"]["base_delay_seconds"],
            max_delay=config["retry"]["max_delay_seconds"],
            exponential_backoff=config["retry"]["exponential_backoff"]
        )
        
        # Rate limiting to prevent overwhelming MongoDB
        self._rate_limiter = RateLimiter(
            rate=config["processing"]["max_concurrent_batches"],
            burst=config["processing"]["max_concurrent_batches"] * 2
        )
        
        # Monitoring
        self.metrics = MetricsCollector()
        self.extraction_metrics = ExtractionMetrics()
        
        # Memory management
        self._max_memory_mb = config["processing"]["max_memory_usage_mb"]
        
        logger.info("MongoDB extractor initialized", extra={
            "database": self.database_name,
            "batch_size": self.batch_size,
            "connection_pool_size": self._connection_pool_size
        })
    
    @with_retry_and_circuit_breaker
    async def connect(self) -> bool:
        """Connect to MongoDB with retry and circuit breaker"""
        async def _connect():
            self.client = AsyncIOMotorClient(
                self.connection_string,
                serverSelectionTimeoutMS=self.config["database"]["server_selection_timeout_ms"],
                socketTimeoutMS=self.config["database"]["socket_timeout_ms"],
                connectTimeoutMS=self.config["database"]["connect_timeout_ms"],
                maxPoolSize=self.config["database"]["max_pool_size"],
                minPoolSize=self.config["database"]["min_pool_size"],
                maxIdleTimeMS=self.config["database"]["max_idle_time_ms"],
                readPreference=ReadPreference.SECONDARY_PREFERRED  # Use secondary for reads when possible
            )
            
            # Test connection with timeout
            async with timeout_context(10.0):
                await self.client.admin.command('ping')
            
            self.database = self.client[self.database_name]
            logger.info("Successfully connected to MongoDB", extra={
                "database": self.database_name,
                "server_info": await self.client.server_info()
            })
            
            return True
        
        return await _connect()
    
    async def disconnect(self):
        """Gracefully disconnect from MongoDB"""
        if self.client:
            self.client.close()
            await self.client.close()  # Ensure all connections are closed
            logger.info("MongoDB connection closed")
        
        self.client = None
        self.database = None
    
    async def extract_collection_stream(
        self,
        collection_name: str,
        filters: Optional[Dict[str, Any]] = None,
        limit: Optional[int] = None,
        progress_callback: Optional[Callable[[int, int], None]] = None
    ) -> AsyncIterator[List[Dict[str, Any]]]:
        """Stream collection data in batches with full production features"""
        
        if self.database is None:
            raise ConnectionError("Not connected to MongoDB")
        
        collection = self.database[collection_name]
        operation_id = f"extract_{collection_name}_{int(time.time())}"
        
        # Build query with default filters
        query = self._build_query(collection_name, filters)
        
        try:
            # Get total count for progress tracking
            total_count = await self._count_documents_with_retry(collection, query)
            
            if limit and limit < total_count:
                total_count = limit
            
            logger.info("Starting collection extraction", extra={
                "collection": collection_name,
                "total_documents": total_count,
                "batch_size": self.batch_size,
                "operation_id": operation_id
            })
            
            await self.metrics.counter("extractions.started", 1.0, {"collection": collection_name})
            
            skip = 0
            processed = 0
            batch_number = 0
            
            while processed < total_count:
                # Rate limiting
                await self._rate_limiter.wait_for_tokens()
                
                # Memory check
                await self._check_memory_usage()
                
                batch_start_time = time.time()
                current_batch_size = min(self.batch_size, total_count - processed)
                
                try:
                    # Extract batch with circuit breaker protection
                    batch = await self._extract_batch_with_resilience(
                        collection, query, skip, current_batch_size
                    )
                    
                    if not batch:
                        logger.warning("Empty batch received, stopping extraction", extra={
                            "collection": collection_name,
                            "skip": skip,
                            "operation_id": operation_id
                        })
                        break
                    
                    # Process batch (convert ObjectIds, validate, etc.)
                    processed_batch = await self._process_batch(batch, collection_name)
                    
                    batch_processing_time = time.time() - batch_start_time
                    batch_number += 1
                    
                    # Update metrics
                    self.extraction_metrics.update_batch_completion(
                        len(processed_batch), batch_processing_time, True
                    )
                    
                    await self.metrics.counter("documents.extracted", len(processed_batch), {
                        "collection": collection_name
                    })
                    await self.metrics.timing("batch.processing_time", batch_processing_time, {
                        "collection": collection_name
                    })
                    
                    # Progress callback
                    if progress_callback:
                        progress_callback(processed + len(batch), total_count)
                    
                    yield processed_batch
                    
                    processed += len(batch)
                    skip += len(batch)
                    
                    # Progress logging
                    if batch_number % 10 == 0:
                        progress_pct = (processed / total_count) * 100
                        logger.info("Extraction progress", extra={
                            "collection": collection_name,
                            "processed": processed,
                            "total": total_count,
                            "progress_percent": progress_pct,
                            "batch_number": batch_number,
                            "operation_id": operation_id
                        })
                
                except Exception as e:
                    batch_processing_time = time.time() - batch_start_time
                    self.extraction_metrics.update_batch_completion(0, batch_processing_time, False)
                    
                    logger.error("Batch extraction failed", error=e, extra={
                        "collection": collection_name,
                        "skip": skip,
                        "batch_size": current_batch_size,
                        "operation_id": operation_id
                    })
                    
                    await self.metrics.counter("extraction.errors", 1.0, {
                        "collection": collection_name,
                        "error_type": type(e).__name__
                    })
                    
                    raise
            
            logger.info("Collection extraction completed", extra={
                "collection": collection_name,
                "total_processed": processed,
                "total_batches": batch_number,
                "operation_id": operation_id,
                "metrics": self.extraction_metrics.to_dict()
            })
            
            await self.metrics.counter("extractions.completed", 1.0, {
                "collection": collection_name,
                "status": "success"
            })
        
        except Exception as e:
            logger.error("Collection extraction failed", error=e, extra={
                "collection": collection_name,
                "operation_id": operation_id
            })
            
            await self.metrics.counter("extractions.completed", 1.0, {
                "collection": collection_name,
                "status": "failure"
            })
            
            raise
    
    async def _extract_batch_with_resilience(
        self,
        collection: AsyncIOMotorCollection,
        query: Dict[str, Any],
        skip: int,
        limit: int
    ) -> List[Dict[str, Any]]:
        """Extract batch with circuit breaker and retry protection"""
        
        @with_retry_and_circuit_breaker(
            self._retry_config,
            self._circuit_breaker,
            (PyMongoError, ConnectionFailure, ServerSelectionTimeoutError)
        )
        async def _extract():
            async with timeout_context(self.config["processing"]["processing_timeout_seconds"]):
                cursor = collection.find(query).skip(skip).limit(limit)
                return await cursor.to_list(length=limit)
        
        return await _extract()
    
    async def _count_documents_with_retry(
        self,
        collection: AsyncIOMotorCollection,
        query: Dict[str, Any]
    ) -> int:
        """Count documents with retry protection"""
        
        @with_retry_and_circuit_breaker(
            self._retry_config,
            self._circuit_breaker,
            (PyMongoError, ConnectionFailure, ServerSelectionTimeoutError)
        )
        async def _count():
            async with timeout_context(30.0):  # 30 second timeout for count operations
                return await collection.count_documents(query)
        
        return await _count()
    
    def _build_query(self, collection_name: str, filters: Optional[Dict[str, Any]]) -> Dict[str, Any]:
        """Build MongoDB query with default filters"""
        query = filters.copy() if filters else {}
        
        # Add default filters for data quality
        if collection_name in ["items", "providers", "customgroups", "customizations", "offers"]:
            query.setdefault("isDeleted", {"$ne": True})
        
        if collection_name == "providers":
            query.setdefault("isBlacklisted", {"$ne": True})
        
        return query
    
    async def _process_batch(self, batch: List[Dict[str, Any]], collection_name: str) -> List[Dict[str, Any]]:
        """Process batch: convert ObjectIds, validate data quality"""
        processed_batch = []
        
        for doc in batch:
            try:
                # Convert ObjectIds to strings for JSON serialization
                processed_doc = self._convert_objectids(doc)
                
                # Add metadata
                processed_doc["_extracted_at"] = datetime.utcnow().isoformat()
                processed_doc["_collection"] = collection_name
                
                processed_batch.append(processed_doc)
                
            except Exception as e:
                logger.warning("Failed to process document", error=e, extra={
                    "collection": collection_name,
                    "document_id": doc.get("_id", "unknown")
                })
                # Continue processing other documents
                continue
        
        return processed_batch
    
    def _convert_objectids(self, doc: Dict[str, Any]) -> Dict[str, Any]:
        """Convert ObjectIds to strings recursively"""
        if isinstance(doc, dict):
            converted = {}
            for key, value in doc.items():
                if isinstance(value, ObjectId):
                    converted[key] = str(value)
                elif isinstance(value, (dict, list)):
                    converted[key] = self._convert_objectids(value)
                else:
                    converted[key] = value
            return converted
        
        elif isinstance(doc, list):
            return [self._convert_objectids(item) for item in doc]
        
        elif isinstance(doc, ObjectId):
            return str(doc)
        
        else:
            return doc
    
    async def _check_memory_usage(self):
        """Check memory usage and pause if necessary"""
        try:
            import psutil
            process = psutil.Process()
            memory_mb = process.memory_info().rss / 1024 / 1024
            
            if memory_mb > self._max_memory_mb:
                logger.warning("High memory usage detected, pausing extraction", extra={
                    "current_memory_mb": memory_mb,
                    "max_memory_mb": self._max_memory_mb
                })
                
                # Pause and trigger garbage collection
                import gc
                gc.collect()
                await asyncio.sleep(1.0)
                
                await self.metrics.counter("memory.high_usage_events", 1.0)
        
        except ImportError:
            # psutil not available, skip memory check
            pass
    
    async def get_collection_metadata(self, collection_name: str) -> Dict[str, Any]:
        """Get comprehensive collection metadata"""
        if self.database is None:
            raise ConnectionError("Not connected to MongoDB")
        
        collection = self.database[collection_name]
        
        try:
            # Basic stats
            stats = await collection.aggregate([
                {"$group": {
                    "_id": None,
                    "total_count": {"$sum": 1},
                    "avg_size": {"$avg": {"$bsonSize": "$$ROOT"}}
                }}
            ]).to_list(1)
            
            basic_stats = stats[0] if stats else {"total_count": 0, "avg_size": 0}
            
            # Index information
            indexes = await collection.list_indexes().to_list(None)
            
            # Sample document for schema analysis
            sample_docs = await collection.aggregate([{"$sample": {"size": 5}}]).to_list(5)
            
            # Field analysis
            field_analysis = {}
            if sample_docs:
                all_fields = set()
                for doc in sample_docs:
                    all_fields.update(self._get_all_field_paths(doc))
                
                field_analysis = {
                    "total_fields": len(all_fields),
                    "field_names": sorted(list(all_fields))
                }
            
            return {
                "collection_name": collection_name,
                "total_documents": basic_stats["total_count"],
                "average_document_size_bytes": basic_stats["avg_size"],
                "indexes": [
                    {
                        "name": idx.get("name"),
                        "key": idx.get("key"),
                        "unique": idx.get("unique", False)
                    }
                    for idx in indexes
                ],
                "field_analysis": field_analysis,
                "sample_documents": sample_docs[:2],  # Return only 2 samples
                "metadata_generated_at": datetime.utcnow().isoformat()
            }
        
        except Exception as e:
            logger.error("Failed to get collection metadata", error=e, extra={
                "collection": collection_name
            })
            raise
    
    def _get_all_field_paths(self, doc: Dict[str, Any], prefix: str = "") -> set:
        """Get all field paths in a document (including nested)"""
        fields = set()
        
        for key, value in doc.items():
            if key.startswith("_"):
                continue  # Skip internal MongoDB fields
                
            field_path = f"{prefix}.{key}" if prefix else key
            fields.add(field_path)
            
            if isinstance(value, dict):
                fields.update(self._get_all_field_paths(value, field_path))
        
        return fields
    
    async def health_check(self) -> Dict[str, Any]:
        """Comprehensive health check"""
        health_status = {
            "status": "healthy",
            "timestamp": time.time(),
            "database_name": self.database_name,
            "circuit_breaker": self._circuit_breaker.get_stats(),
            "extraction_metrics": self.extraction_metrics.to_dict()
        }
        
        try:
            if self.client is None:
                health_status.update({
                    "status": "unhealthy",
                    "error": "Not connected to database"
                })
                return health_status
            
            # Test database connectivity
            async with timeout_context(5.0):
                await self.client.admin.command('ping')
            
            # Get server status
            server_info = await self.client.server_info()
            health_status.update({
                "mongodb_version": server_info.get("version"),
                "connection_pool_size": self._connection_pool_size,
                "rate_limiter_tokens": getattr(self._rate_limiter, 'tokens', 0)
            })
        
        except Exception as e:
            health_status.update({
                "status": "unhealthy",
                "error": str(e)
            })
        
        return health_status
    
    def get_metrics_summary(self) -> Dict[str, Any]:
        """Get comprehensive metrics summary"""
        return {
            "extraction_metrics": self.extraction_metrics.to_dict(),
            "circuit_breaker_stats": self._circuit_breaker.get_stats(),
            "all_metrics": self.metrics.get_all_metrics()
        }