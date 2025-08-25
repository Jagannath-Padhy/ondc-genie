"""Production-ready ONDC Data Pipeline with complete ETL capabilities"""

import asyncio
import logging
from typing import Dict, Any, List, Optional, Callable, AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime
import time
import uuid
from contextlib import asynccontextmanager

from ..extractors.mongodb_extractor import ProductionMongoDBExtractor
from ..validators.data_validator import ProductionDataValidator
from ..utils.resilience import HealthCheck, ResourceMonitor
from ..utils.monitoring import PipelineMonitor, StructuredLogger, measure_time
from ...config.production import ProductionConfig, get_config

logger = StructuredLogger(__name__)

@dataclass
class PipelineExecutionContext:
    """Context for pipeline execution"""
    pipeline_id: str
    execution_id: str
    start_time: datetime
    config: ProductionConfig
    collections_to_process: List[str]
    total_collections: int = 0
    processed_collections: int = 0
    total_documents: int = 0
    processed_documents: int = 0
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    
    @property
    def progress_percentage(self) -> float:
        """Calculate overall progress percentage"""
        if self.total_collections == 0:
            return 0.0
        return (self.processed_collections / self.total_collections) * 100
    
    @property
    def elapsed_time_seconds(self) -> float:
        """Get elapsed time in seconds"""
        return (datetime.utcnow() - self.start_time).total_seconds()
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert context to dictionary"""
        return {
            "pipeline_id": self.pipeline_id,
            "execution_id": self.execution_id,
            "start_time": self.start_time.isoformat(),
            "elapsed_time_seconds": self.elapsed_time_seconds,
            "total_collections": self.total_collections,
            "processed_collections": self.processed_collections,
            "total_documents": self.total_documents,
            "processed_documents": self.processed_documents,
            "progress_percentage": self.progress_percentage,
            "errors": self.errors,
            "warnings": self.warnings
        }

class ProductionDataPipeline:
    """Production-ready ONDC data pipeline with complete ETL capabilities"""
    
    def __init__(self, config: Optional[ProductionConfig] = None):
        self.config = config or get_config()
        self.pipeline_id = f"ondc-pipeline-{int(time.time())}"
        
        # Initialize components
        self.extractor: Optional[ProductionMongoDBExtractor] = None
        self.validator = ProductionDataValidator()
        self.monitor = PipelineMonitor()
        self.resource_monitor = ResourceMonitor()
        
        # Health checks
        self.health_checks: Dict[str, HealthCheck] = {}
        self._setup_health_checks()
        
        # State management
        self._is_initialized = False
        self._is_running = False
        self._shutdown_requested = False
        
        # Callbacks for extensibility
        self.progress_callbacks: List[Callable[[PipelineExecutionContext], None]] = []
        self.data_processors: List[Callable[[str, List[Dict[str, Any]]], List[Dict[str, Any]]]] = []
        
        logger.info("Production pipeline initialized", extra={
            "pipeline_id": self.pipeline_id,
            "environment": self.config.environment,
            "version": self.config.version
        })
    
    def _setup_health_checks(self):
        """Setup health checks for all components"""
        self.health_checks["database"] = HealthCheck("database_connection")
        self.health_checks["memory"] = HealthCheck("memory_usage")
        self.health_checks["pipeline_state"] = HealthCheck("pipeline_state")
    
    async def initialize(self) -> bool:
        """Initialize the pipeline with all components"""
        if self._is_initialized:
            logger.warning("Pipeline already initialized")
            return True
        
        try:
            logger.info("Initializing production pipeline", extra={
                "pipeline_id": self.pipeline_id
            })
            
            # Validate configuration
            self.config.validate()
            
            # Initialize extractor
            self.extractor = ProductionMongoDBExtractor(self.config.to_dict())
            connected = await self.extractor.connect()
            
            if not connected:
                raise RuntimeError("Failed to connect to database")
            
            # Setup health check functions
            await self._setup_health_check_functions()
            
            # Run initial health checks
            health_results = await self.run_health_checks()
            if not all(check["healthy"] for check in health_results.values()):
                raise RuntimeError(f"Health checks failed: {health_results}")
            
            self._is_initialized = True
            
            logger.info("Pipeline initialization completed", extra={
                "pipeline_id": self.pipeline_id,
                "health_status": health_results
            })
            
            return True
            
        except Exception as e:
            logger.error("Pipeline initialization failed", error=e, extra={
                "pipeline_id": self.pipeline_id
            })
            await self.cleanup()
            return False
    
    async def _setup_health_check_functions(self):
        """Setup health check functions"""
        
        async def check_database():
            if self.extractor:
                health = await self.extractor.health_check()
                if health["status"] != "healthy":
                    raise RuntimeError(f"Database unhealthy: {health.get('error')}")
        
        async def check_memory():
            memory_usage = self.resource_monitor.get_memory_usage_mb()
            max_memory = self.config.processing.max_memory_usage_mb
            if memory_usage > max_memory * 0.9:  # 90% threshold
                raise RuntimeError(f"Memory usage too high: {memory_usage}MB > {max_memory * 0.9}MB")
        
        async def check_pipeline_state():
            if self._shutdown_requested:
                raise RuntimeError("Pipeline shutdown requested")
        
        self.health_checks["database"].check = check_database
        self.health_checks["memory"].check = check_memory
        self.health_checks["pipeline_state"].check = check_pipeline_state
    
    async def run_health_checks(self) -> Dict[str, Any]:
        """Run all health checks"""
        results = {}
        
        for name, health_check in self.health_checks.items():
            try:
                await health_check.check(health_check.check)
                results[name] = {
                    "healthy": health_check.is_healthy,
                    "last_check": health_check.last_check_time,
                    "error": health_check.error_message
                }
            except Exception as e:
                results[name] = {
                    "healthy": False,
                    "error": str(e),
                    "last_check": time.time()
                }
        
        return results
    
    def add_progress_callback(self, callback: Callable[[PipelineExecutionContext], None]):
        """Add progress callback function"""
        self.progress_callbacks.append(callback)
    
    def add_data_processor(self, processor: Callable[[str, List[Dict[str, Any]]], List[Dict[str, Any]]]):
        """Add custom data processor function"""
        self.data_processors.append(processor)
    
    async def extract_and_process(
        self,
        collections: Optional[List[str]] = None,
        limit_per_collection: Optional[int] = None,
        enable_validation: bool = True
    ) -> Dict[str, Any]:
        """Extract and process data with full pipeline capabilities"""
        
        if not self._is_initialized:
            raise RuntimeError("Pipeline not initialized")
        
        if self._is_running:
            raise RuntimeError("Pipeline already running")
        
        self._is_running = True
        execution_id = str(uuid.uuid4())
        
        # Create execution context
        context = PipelineExecutionContext(
            pipeline_id=self.pipeline_id,
            execution_id=execution_id,
            start_time=datetime.utcnow(),
            config=self.config,
            collections_to_process=collections or self.config.collections_to_process
        )
        
        try:
            logger.info("Starting pipeline execution", extra=context.to_dict())
            await self.monitor.record_pipeline_start(self.pipeline_id)
            
            # Initialize progress tracking
            context.total_collections = len(context.collections_to_process)
            
            results = {
                "execution_context": context.to_dict(),
                "collections": {},
                "summary": {
                    "total_collections_processed": 0,
                    "total_documents_processed": 0,
                    "total_validation_errors": 0,
                    "total_processing_time_seconds": 0,
                    "success": False
                }
            }
            
            # Process each collection
            for collection_name in context.collections_to_process:
                if self._shutdown_requested:
                    logger.warning("Shutdown requested, stopping pipeline")
                    break
                
                collection_result = await self._process_collection(
                    collection_name, context, limit_per_collection, enable_validation
                )
                
                results["collections"][collection_name] = collection_result
                context.processed_collections += 1
                
                # Update summary
                results["summary"]["total_collections_processed"] += 1
                results["summary"]["total_documents_processed"] += collection_result.get("documents_processed", 0)
                results["summary"]["total_validation_errors"] += collection_result.get("validation_errors", 0)
                
                # Trigger progress callbacks
                await self._trigger_progress_callbacks(context)
            
            # Calculate final metrics
            results["summary"]["total_processing_time_seconds"] = context.elapsed_time_seconds
            results["summary"]["success"] = len(context.errors) == 0
            results["summary"]["documents_per_second"] = (
                results["summary"]["total_documents_processed"] / max(context.elapsed_time_seconds, 1)
            )
            
            # Record pipeline completion
            await self.monitor.record_pipeline_end(
                self.pipeline_id,
                results["summary"]["success"],
                results["summary"]["total_documents_processed"]
            )
            
            logger.info("Pipeline execution completed", extra={
                **context.to_dict(),
                "summary": results["summary"]
            })
            
            return results
            
        except Exception as e:
            context.errors.append(str(e))
            
            logger.error("Pipeline execution failed", error=e, extra=context.to_dict())
            
            await self.monitor.record_pipeline_end(self.pipeline_id, False, context.processed_documents)
            
            raise
        
        finally:
            self._is_running = False
    
    async def _process_collection(
        self,
        collection_name: str,
        context: PipelineExecutionContext,
        limit: Optional[int],
        enable_validation: bool
    ) -> Dict[str, Any]:
        """Process a single collection with full ETL pipeline"""
        
        collection_start_time = time.time()
        
        logger.info("Processing collection", extra={
            "collection": collection_name,
            "limit": limit,
            "validation_enabled": enable_validation,
            "execution_id": context.execution_id
        })
        
        collection_result = {
            "collection_name": collection_name,
            "documents_processed": 0,
            "documents_valid": 0,
            "validation_errors": 0,
            "validation_warnings": 0,
            "processing_time_seconds": 0,
            "batches_processed": 0,
            "success": False,
            "error_details": []
        }
        
        try:
            batch_count = 0
            total_documents = 0
            total_validation_errors = 0
            total_validation_warnings = 0
            
            # Extract data in batches
            async for batch in self.extractor.extract_collection_stream(
                collection_name=collection_name,
                limit=limit,
                progress_callback=lambda processed, total: self._update_progress(context, processed, total)
            ):
                batch_count += 1
                
                # Apply custom data processors
                processed_batch = batch
                for processor in self.data_processors:
                    try:
                        processed_batch = processor(collection_name, processed_batch)
                    except Exception as e:
                        logger.warning("Data processor failed", error=e, extra={
                            "collection": collection_name,
                            "processor": processor.__name__ if hasattr(processor, '__name__') else 'unknown'
                        })
                
                # Validate data if enabled
                if enable_validation:
                    validation_result = self.validator.validate_batch(collection_name, processed_batch)
                    total_validation_errors += validation_result["summary"]["total_errors"]
                    total_validation_warnings += validation_result["summary"]["total_warnings"]
                    
                    # Log validation issues for first few batches
                    if batch_count <= 3 and validation_result["summary"]["total_errors"] > 0:
                        logger.warning("Validation errors found in batch", extra={
                            "collection": collection_name,
                            "batch_number": batch_count,
                            "errors": validation_result["summary"]["total_errors"],
                            "warnings": validation_result["summary"]["total_warnings"]
                        })
                
                total_documents += len(processed_batch)
                context.processed_documents += len(processed_batch)
                
                # Record batch metrics
                await self.monitor.record_collection_processing(
                    collection_name, len(processed_batch), time.time() - collection_start_time
                )
                
                # Memory and health checks every 10 batches
                if batch_count % 10 == 0:
                    health_results = await self.run_health_checks()
                    if not all(check.get("healthy", False) for check in health_results.values()):
                        logger.warning("Health check issues detected", extra={
                            "collection": collection_name,
                            "batch_number": batch_count,
                            "health_status": health_results
                        })
            
            # Update collection result
            collection_result.update({
                "documents_processed": total_documents,
                "documents_valid": total_documents - total_validation_errors,
                "validation_errors": total_validation_errors,
                "validation_warnings": total_validation_warnings,
                "processing_time_seconds": time.time() - collection_start_time,
                "batches_processed": batch_count,
                "success": True
            })
            
            logger.info("Collection processing completed", extra={
                **collection_result,
                "execution_id": context.execution_id
            })
            
        except Exception as e:
            error_msg = f"Failed to process collection {collection_name}: {str(e)}"
            context.errors.append(error_msg)
            collection_result["error_details"].append(error_msg)
            collection_result["processing_time_seconds"] = time.time() - collection_start_time
            
            logger.error("Collection processing failed", error=e, extra={
                "collection": collection_name,
                "execution_id": context.execution_id
            })
            
            await self.monitor.record_error("collection_processing_failed", "extract", collection_name)
        
        return collection_result
    
    def _update_progress(self, context: PipelineExecutionContext, processed: int, total: int):
        """Update progress in context"""
        # This could be enhanced to provide more granular progress tracking
        pass
    
    async def _trigger_progress_callbacks(self, context: PipelineExecutionContext):
        """Trigger all registered progress callbacks"""
        for callback in self.progress_callbacks:
            try:
                callback(context)
            except Exception as e:
                logger.warning("Progress callback failed", error=e)
    
    async def get_pipeline_status(self) -> Dict[str, Any]:
        """Get comprehensive pipeline status"""
        health_status = await self.run_health_checks()
        resource_stats = self.resource_monitor.get_stats()
        
        status = {
            "pipeline_id": self.pipeline_id,
            "is_initialized": self._is_initialized,
            "is_running": self._is_running,
            "shutdown_requested": self._shutdown_requested,
            "health_checks": health_status,
            "resource_usage": resource_stats,
            "config": {
                "environment": self.config.environment,
                "version": self.config.version,
                "batch_size": self.config.processing.batch_size,
                "collections": self.config.collections_to_process
            },
            "timestamp": time.time()
        }
        
        # Add extractor metrics if available
        if self.extractor:
            status["extractor_metrics"] = self.extractor.get_metrics_summary()
        
        return status
    
    async def request_shutdown(self):
        """Request graceful shutdown"""
        self._shutdown_requested = True
        logger.info("Pipeline shutdown requested", extra={
            "pipeline_id": self.pipeline_id
        })
    
    async def cleanup(self):
        """Clean up all resources"""
        logger.info("Starting pipeline cleanup", extra={
            "pipeline_id": self.pipeline_id
        })
        
        self._is_running = False
        
        if self.extractor:
            await self.extractor.disconnect()
        
        logger.info("Pipeline cleanup completed", extra={
            "pipeline_id": self.pipeline_id
        })
    
    @asynccontextmanager
    async def managed_execution(self):
        """Context manager for managed pipeline execution"""
        try:
            if not await self.initialize():
                raise RuntimeError("Failed to initialize pipeline")
            
            yield self
            
        finally:
            await self.cleanup()

# Factory function for easy pipeline creation
def create_production_pipeline(config: Optional[ProductionConfig] = None) -> ProductionDataPipeline:
    """Create a production-ready data pipeline"""
    return ProductionDataPipeline(config)

# Example usage function
async def run_full_catalog_extraction():
    """Example: Run full catalog extraction"""
    config = get_config()
    
    async with create_production_pipeline(config).managed_execution() as pipeline:
        # Add progress callback
        def progress_callback(context):
            print(f"Progress: {context.progress_percentage:.1f}% "
                  f"({context.processed_collections}/{context.total_collections} collections)")
        
        pipeline.add_progress_callback(progress_callback)
        
        # Run extraction
        results = await pipeline.extract_and_process(
            collections=["items", "providers"],
            limit_per_collection=1000,  # Limit for testing
            enable_validation=True
        )
        
        print(f"Extraction completed: {results['summary']}")
        return results