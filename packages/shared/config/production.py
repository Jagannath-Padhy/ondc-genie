"""Production Configuration for ONDC Data Pipeline"""

import os
import logging
from typing import Dict, Any, List, Optional
from dataclasses import dataclass, field
from pathlib import Path

@dataclass
class DatabaseConfig:
    """Database configuration"""
    connection_string: str = ""
    database_name: str = ""
    max_pool_size: int = 50
    min_pool_size: int = 5
    max_idle_time_ms: int = 30000
    server_selection_timeout_ms: int = 10000
    socket_timeout_ms: int = 30000
    connect_timeout_ms: int = 10000
    
    def validate(self) -> bool:
        """Validate database configuration"""
        if not self.connection_string:
            raise ValueError("Database connection string is required")
        if not self.database_name:
            raise ValueError("Database name is required")
        return True

@dataclass
class ProcessingConfig:
    """Processing configuration"""
    batch_size: int = 1000
    max_concurrent_batches: int = 5
    max_memory_usage_mb: int = 1024
    processing_timeout_seconds: int = 300
    enable_parallel_processing: bool = True
    
    def validate(self) -> bool:
        """Validate processing configuration"""
        if self.batch_size <= 0:
            raise ValueError("Batch size must be positive")
        if self.max_concurrent_batches <= 0:
            raise ValueError("Max concurrent batches must be positive")
        return True

@dataclass
class RetryConfig:
    """Retry and circuit breaker configuration"""
    max_retries: int = 3
    base_delay_seconds: float = 1.0
    max_delay_seconds: float = 60.0
    exponential_backoff: bool = True
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_reset_timeout: int = 60
    
    def validate(self) -> bool:
        """Validate retry configuration"""
        if self.max_retries < 0:
            raise ValueError("Max retries cannot be negative")
        if self.base_delay_seconds < 0:
            raise ValueError("Base delay cannot be negative")
        return True

@dataclass
class LoggingConfig:
    """Logging configuration"""
    level: str = "INFO"
    format: str = "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    enable_structured_logging: bool = True
    log_file: Optional[str] = None
    max_file_size_mb: int = 100
    backup_count: int = 5
    
    def validate(self) -> bool:
        """Validate logging configuration"""
        valid_levels = ["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]
        if self.level not in valid_levels:
            raise ValueError(f"Log level must be one of {valid_levels}")
        return True

@dataclass
class MonitoringConfig:
    """Monitoring and metrics configuration"""
    enable_metrics: bool = True
    metrics_port: int = 9090
    enable_health_checks: bool = True
    health_check_port: int = 8080
    enable_profiling: bool = False
    
    def validate(self) -> bool:
        """Validate monitoring configuration"""
        if self.metrics_port <= 0 or self.metrics_port > 65535:
            raise ValueError("Metrics port must be between 1-65535")
        if self.health_check_port <= 0 or self.health_check_port > 65535:
            raise ValueError("Health check port must be between 1-65535")
        return True

@dataclass
class ValidationConfig:
    """Data validation configuration"""
    enable_schema_validation: bool = True
    enable_data_quality_checks: bool = True
    skip_invalid_documents: bool = True
    max_validation_errors: int = 100
    required_fields: List[str] = field(default_factory=lambda: ["id", "descriptor"])
    
    def validate(self) -> bool:
        """Validate validation configuration"""
        if self.max_validation_errors < 0:
            raise ValueError("Max validation errors cannot be negative")
        return True

@dataclass
class VectorConfig:
    """Vector database configuration"""
    collection_name: str = "ondc_products"  # Updated to match current collection
    embedding_model: str = "gemini-embedding-001"  # Gemini embedding model
    embedding_provider: str = "gemini"  # Provider type
    vector_dimension: int = 768  # Gemini embedding dimensions
    enable_vector_sync: bool = True
    batch_size: int = 100
    max_cost_usd_per_batch: float = 10.0  # Cost protection
    
    def validate(self) -> bool:
        """Validate vector configuration"""
        if not self.collection_name:
            raise ValueError("Vector collection name is required")
        if self.vector_dimension <= 0:
            raise ValueError("Vector dimension must be positive")
        return True

@dataclass
class ProductionConfig:
    """Complete production configuration"""
    environment: str = "production"
    app_name: str = "ondc-data-pipeline"
    version: str = "1.0.0"
    
    # Component configurations
    database: DatabaseConfig = field(default_factory=DatabaseConfig)
    processing: ProcessingConfig = field(default_factory=ProcessingConfig)
    retry: RetryConfig = field(default_factory=RetryConfig)
    logging: LoggingConfig = field(default_factory=LoggingConfig)
    monitoring: MonitoringConfig = field(default_factory=MonitoringConfig)
    validation: ValidationConfig = field(default_factory=ValidationConfig)
    vector: VectorConfig = field(default_factory=VectorConfig)
    
    # Collections to process
    collections_to_process: List[str] = field(default_factory=lambda: [
        "items", "providers", "bpps", "customgroups", 
        "customizations", "offers", "variantgroups"
    ])
    
    # Feature flags
    enable_real_time_sync: bool = False
    enable_data_deduplication: bool = True
    enable_performance_optimization: bool = True
    
    @classmethod
    def from_env(cls, env_prefix: str = "") -> "ProductionConfig":
        """Create configuration from environment variables"""
        config = cls()
        
        # Database configuration
        config.database = DatabaseConfig(
            connection_string=os.getenv(f"{env_prefix}DB_URI", "mongodb://localhost:27017/catalog_db"),
            database_name=os.getenv(f"{env_prefix}MONGODB_DATABASE", "catalog_db"),
            max_pool_size=int(os.getenv(f"{env_prefix}DB_MAX_POOL_SIZE", "50")),
            min_pool_size=int(os.getenv(f"{env_prefix}DB_MIN_POOL_SIZE", "5")),
            server_selection_timeout_ms=int(os.getenv(f"{env_prefix}DB_TIMEOUT_MS", "10000"))
        )
        
        # Processing configuration
        config.processing = ProcessingConfig(
            batch_size=int(os.getenv(f"{env_prefix}BATCH_SIZE", "1000")),
            max_concurrent_batches=int(os.getenv(f"{env_prefix}MAX_CONCURRENT_BATCHES", "5")),
            max_memory_usage_mb=int(os.getenv(f"{env_prefix}MAX_MEMORY_MB", "1024")),
            processing_timeout_seconds=int(os.getenv(f"{env_prefix}PROCESSING_TIMEOUT", "300"))
        )
        
        # Retry configuration
        config.retry = RetryConfig(
            max_retries=int(os.getenv(f"{env_prefix}MAX_RETRIES", "3")),
            base_delay_seconds=float(os.getenv(f"{env_prefix}BASE_DELAY", "1.0")),
            max_delay_seconds=float(os.getenv(f"{env_prefix}MAX_DELAY", "60.0"))
        )
        
        # Logging configuration
        config.logging = LoggingConfig(
            level=os.getenv(f"{env_prefix}LOG_LEVEL", "INFO"),
            log_file=os.getenv(f"{env_prefix}LOG_FILE"),
            enable_structured_logging=os.getenv(f"{env_prefix}STRUCTURED_LOGGING", "true").lower() == "true"
        )
        
        # Monitoring configuration
        config.monitoring = MonitoringConfig(
            enable_metrics=os.getenv(f"{env_prefix}ENABLE_METRICS", "true").lower() == "true",
            metrics_port=int(os.getenv(f"{env_prefix}METRICS_PORT", "9090")),
            enable_health_checks=os.getenv(f"{env_prefix}ENABLE_HEALTH_CHECKS", "true").lower() == "true",
            health_check_port=int(os.getenv(f"{env_prefix}HEALTH_CHECK_PORT", "8080"))
        )
        
        # Vector configuration
        config.vector = VectorConfig(
            collection_name=os.getenv(f"{env_prefix}VECTOR_COLLECTION", "ondc_products"),
            embedding_model=os.getenv(f"{env_prefix}EMBEDDING_MODEL", "gemini-embedding-001"),
            embedding_provider=os.getenv(f"{env_prefix}EMBEDDING_PROVIDER", "gemini"),
            vector_dimension=int(os.getenv(f"{env_prefix}VECTOR_DIMENSION", "768")),
            enable_vector_sync=os.getenv(f"{env_prefix}ENABLE_VECTOR_SYNC", "true").lower() == "true",
            max_cost_usd_per_batch=float(os.getenv(f"{env_prefix}MAX_COST_PER_BATCH", "10.0"))
        )
        
        # Environment settings
        config.environment = os.getenv(f"{env_prefix}ENVIRONMENT", "production")
        config.enable_real_time_sync = os.getenv(f"{env_prefix}ENABLE_REAL_TIME_SYNC", "false").lower() == "true"
        
        return config
    
    def validate(self) -> bool:
        """Validate entire configuration"""
        try:
            self.database.validate()
            self.processing.validate()
            self.retry.validate()
            self.logging.validate()
            self.monitoring.validate()
            self.validation.validate()
            self.vector.validate()
            
            # Additional cross-component validations
            if self.monitoring.metrics_port == self.monitoring.health_check_port:
                raise ValueError("Metrics port and health check port cannot be the same")
            
            return True
            
        except Exception as e:
            logging.error(f"Configuration validation failed: {e}")
            raise
    
    def to_dict(self) -> Dict[str, Any]:
        """Convert configuration to dictionary"""
        return {
            "environment": self.environment,
            "app_name": self.app_name,
            "version": self.version,
            "database": self.database.__dict__,
            "processing": self.processing.__dict__,
            "retry": self.retry.__dict__,
            "logging": self.logging.__dict__,
            "monitoring": self.monitoring.__dict__,
            "validation": self.validation.__dict__,
            "vector": self.vector.__dict__,
            "collections_to_process": self.collections_to_process,
            "feature_flags": {
                "enable_real_time_sync": self.enable_real_time_sync,
                "enable_data_deduplication": self.enable_data_deduplication,
                "enable_performance_optimization": self.enable_performance_optimization
            }
        }
    
    def get_log_config(self) -> Dict[str, Any]:
        """Get logging configuration for Python logging module"""
        log_config = {
            "version": 1,
            "disable_existing_loggers": False,
            "formatters": {
                "standard": {
                    "format": self.logging.format
                },
                "structured": {
                    "format": "%(asctime)s | %(name)s | %(levelname)s | %(message)s | %(pathname)s:%(lineno)d"
                }
            },
            "handlers": {
                "console": {
                    "level": self.logging.level,
                    "class": "logging.StreamHandler",
                    "formatter": "structured" if self.logging.enable_structured_logging else "standard"
                }
            },
            "loggers": {
                "": {
                    "handlers": ["console"],
                    "level": self.logging.level,
                    "propagate": False
                }
            }
        }
        
        # Add file handler if log file is specified
        if self.logging.log_file:
            log_config["handlers"]["file"] = {
                "level": self.logging.level,
                "class": "logging.handlers.RotatingFileHandler",
                "filename": self.logging.log_file,
                "maxBytes": self.logging.max_file_size_mb * 1024 * 1024,
                "backupCount": self.logging.backup_count,
                "formatter": "structured" if self.logging.enable_structured_logging else "standard"
            }
            log_config["loggers"][""]["handlers"].append("file")
        
        return log_config

# Global configuration instance
config = ProductionConfig.from_env()

def get_config() -> ProductionConfig:
    """Get global configuration instance"""
    return config

def validate_config() -> bool:
    """Validate global configuration"""
    return config.validate()