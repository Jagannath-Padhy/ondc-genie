"""Production monitoring and metrics system"""

import time
import asyncio
import logging
from typing import Dict, Any, Optional, List, Callable
from dataclasses import dataclass, field
from collections import defaultdict, deque
from contextlib import asynccontextmanager
import json
from datetime import datetime

logger = logging.getLogger(__name__)

@dataclass
class MetricPoint:
    """Individual metric data point"""
    name: str
    value: float
    timestamp: float
    tags: Dict[str, str] = field(default_factory=dict)
    
    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "value": self.value,
            "timestamp": self.timestamp,
            "tags": self.tags
        }

class MetricsCollector:
    """Production metrics collector with aggregation"""
    
    def __init__(self, max_points_per_metric: int = 1000):
        self._metrics: Dict[str, deque] = defaultdict(lambda: deque(maxlen=max_points_per_metric))
        self._counters: Dict[str, float] = defaultdict(float)
        self._gauges: Dict[str, float] = defaultdict(float)
        self._histograms: Dict[str, List[float]] = defaultdict(list)
        self._lock = asyncio.Lock()
    
    async def counter(self, name: str, value: float = 1.0, tags: Dict[str, str] = None):
        """Increment counter metric"""
        async with self._lock:
            key = self._make_key(name, tags)
            self._counters[key] += value
            await self._record_point(name, self._counters[key], tags)
    
    async def gauge(self, name: str, value: float, tags: Dict[str, str] = None):
        """Set gauge metric"""
        async with self._lock:
            key = self._make_key(name, tags)
            self._gauges[key] = value
            await self._record_point(name, value, tags)
    
    async def histogram(self, name: str, value: float, tags: Dict[str, str] = None):
        """Record histogram metric"""
        async with self._lock:
            key = self._make_key(name, tags)
            self._histograms[key].append(value)
            
            # Keep only recent values (sliding window)
            if len(self._histograms[key]) > 1000:
                self._histograms[key] = self._histograms[key][-1000:]
            
            await self._record_point(name, value, tags)
    
    async def timing(self, name: str, duration_seconds: float, tags: Dict[str, str] = None):
        """Record timing metric"""
        await self.histogram(f"{name}.duration_seconds", duration_seconds, tags)
    
    def _make_key(self, name: str, tags: Dict[str, str] = None) -> str:
        """Create unique key for metric with tags"""
        if not tags:
            return name
        
        tag_str = ",".join(f"{k}={v}" for k, v in sorted(tags.items()))
        return f"{name}[{tag_str}]"
    
    async def _record_point(self, name: str, value: float, tags: Dict[str, str] = None):
        """Record metric point with timestamp"""
        point = MetricPoint(
            name=name,
            value=value,
            timestamp=time.time(),
            tags=tags or {}
        )
        self._metrics[name].append(point)
    
    def get_counter(self, name: str, tags: Dict[str, str] = None) -> float:
        """Get current counter value"""
        key = self._make_key(name, tags)
        return self._counters.get(key, 0.0)
    
    def get_gauge(self, name: str, tags: Dict[str, str] = None) -> float:
        """Get current gauge value"""
        key = self._make_key(name, tags)
        return self._gauges.get(key, 0.0)
    
    def get_histogram_stats(self, name: str, tags: Dict[str, str] = None) -> Dict[str, float]:
        """Get histogram statistics"""
        key = self._make_key(name, tags)
        values = self._histograms.get(key, [])
        
        if not values:
            return {"count": 0, "min": 0, "max": 0, "mean": 0, "p95": 0, "p99": 0}
        
        sorted_values = sorted(values)
        count = len(sorted_values)
        
        return {
            "count": count,
            "min": min(values),
            "max": max(values),
            "mean": sum(values) / count,
            "p50": sorted_values[int(count * 0.5)],
            "p95": sorted_values[int(count * 0.95)],
            "p99": sorted_values[int(count * 0.99)]
        }
    
    def get_all_metrics(self) -> Dict[str, Any]:
        """Get all current metrics"""
        return {
            "counters": dict(self._counters),
            "gauges": dict(self._gauges),
            "histograms": {k: self.get_histogram_stats(k.split('[')[0]) for k in self._histograms.keys()},
            "timestamp": time.time()
        }

@asynccontextmanager
async def measure_time(metrics: MetricsCollector, metric_name: str, tags: Dict[str, str] = None):
    """Context manager to measure execution time"""
    start_time = time.time()
    try:
        yield
    finally:
        duration = time.time() - start_time
        await metrics.timing(metric_name, duration, tags)

class PerformanceMonitor:
    """Monitor pipeline performance metrics"""
    
    def __init__(self, metrics_collector: MetricsCollector):
        self.metrics = metrics_collector
        self._operation_starts: Dict[str, float] = {}
    
    async def start_operation(self, operation_id: str, operation_type: str):
        """Start tracking an operation"""
        self._operation_starts[operation_id] = time.time()
        await self.metrics.counter(f"operations.started", 1.0, {"type": operation_type})
    
    async def end_operation(self, operation_id: str, operation_type: str, success: bool = True):
        """End tracking an operation"""
        start_time = self._operation_starts.pop(operation_id, time.time())
        duration = time.time() - start_time
        
        status = "success" if success else "failure"
        tags = {"type": operation_type, "status": status}
        
        await self.metrics.timing("operations.duration", duration, tags)
        await self.metrics.counter(f"operations.completed", 1.0, tags)
    
    async def record_throughput(self, operation_type: str, count: int):
        """Record throughput metrics"""
        await self.metrics.counter(f"throughput.items_processed", count, {"type": operation_type})
    
    async def record_error(self, error_type: str, operation_type: str):
        """Record error metrics"""
        await self.metrics.counter("errors.total", 1.0, {
            "error_type": error_type,
            "operation_type": operation_type
        })

class StructuredLogger:
    """Production-ready structured logger"""
    
    def __init__(self, name: str, extra_fields: Dict[str, Any] = None):
        self.logger = logging.getLogger(name)
        self.extra_fields = extra_fields or {}
        self.request_id: Optional[str] = None
    
    def set_request_id(self, request_id: str):
        """Set request ID for correlation"""
        self.request_id = request_id
    
    def _create_log_data(self, message: str, **kwargs) -> Dict[str, Any]:
        """Create structured log data"""
        log_data = {
            "timestamp": datetime.utcnow().isoformat(),
            "message": message,
            **self.extra_fields
        }
        
        if self.request_id:
            log_data["request_id"] = self.request_id
        
        log_data.update(kwargs)
        return log_data
    
    def debug(self, message: str, **kwargs):
        """Debug level structured logging"""
        log_data = self._create_log_data(message, **kwargs)
        self.logger.debug(json.dumps(log_data))
    
    def info(self, message: str, **kwargs):
        """Info level structured logging"""
        log_data = self._create_log_data(message, **kwargs)
        self.logger.info(json.dumps(log_data))
    
    def warning(self, message: str, **kwargs):
        """Warning level structured logging"""
        log_data = self._create_log_data(message, **kwargs)
        self.logger.warning(json.dumps(log_data))
    
    def error(self, message: str, error: Exception = None, **kwargs):
        """Error level structured logging"""
        log_data = self._create_log_data(message, **kwargs)
        
        if error:
            log_data.update({
                "error_type": type(error).__name__,
                "error_message": str(error),
                "error_traceback": self._get_traceback(error)
            })
        
        self.logger.error(json.dumps(log_data))
    
    def _get_traceback(self, error: Exception) -> Optional[str]:
        """Get formatted traceback"""
        try:
            import traceback
            return traceback.format_exception(type(error), error, error.__traceback__)
        except Exception:
            return None

class AlertManager:
    """Alert manager for critical events"""
    
    def __init__(self, metrics_collector: MetricsCollector):
        self.metrics = metrics_collector
        self._alert_handlers: List[Callable] = []
        self._alert_thresholds: Dict[str, float] = {}
    
    def add_alert_handler(self, handler: Callable):
        """Add alert handler function"""
        self._alert_handlers.append(handler)
    
    def set_threshold(self, metric_name: str, threshold: float):
        """Set alert threshold for metric"""
        self._alert_thresholds[metric_name] = threshold
    
    async def check_alerts(self):
        """Check all metrics against thresholds"""
        for metric_name, threshold in self._alert_thresholds.items():
            current_value = self.metrics.get_gauge(metric_name)
            
            if current_value > threshold:
                await self._trigger_alert(metric_name, current_value, threshold)
    
    async def _trigger_alert(self, metric_name: str, value: float, threshold: float):
        """Trigger alert for metric threshold breach"""
        alert_data = {
            "metric": metric_name,
            "value": value,
            "threshold": threshold,
            "timestamp": time.time(),
            "severity": "critical" if value > threshold * 1.5 else "warning"
        }
        
        # Call all alert handlers
        for handler in self._alert_handlers:
            try:
                await handler(alert_data)
            except Exception as e:
                logger.error(f"Alert handler failed: {e}")

class HealthCheckManager:
    """Manage multiple health checks"""
    
    def __init__(self):
        self._checks: Dict[str, Callable] = {}
        self._results: Dict[str, Dict[str, Any]] = {}
    
    def register_check(self, name: str, check_func: Callable):
        """Register a health check function"""
        self._checks[name] = check_func
    
    async def run_check(self, name: str) -> Dict[str, Any]:
        """Run a specific health check"""
        if name not in self._checks:
            return {"status": "unknown", "error": f"Health check '{name}' not found"}
        
        try:
            start_time = time.time()
            await self._checks[name]()
            duration = time.time() - start_time
            
            result = {
                "status": "healthy",
                "duration_seconds": duration,
                "timestamp": time.time()
            }
            
        except Exception as e:
            result = {
                "status": "unhealthy",
                "error": str(e),
                "timestamp": time.time()
            }
        
        self._results[name] = result
        return result
    
    async def run_all_checks(self) -> Dict[str, Any]:
        """Run all registered health checks"""
        results = {}
        overall_healthy = True
        
        for name in self._checks.keys():
            result = await self.run_check(name)
            results[name] = result
            
            if result["status"] != "healthy":
                overall_healthy = False
        
        return {
            "overall_status": "healthy" if overall_healthy else "unhealthy",
            "checks": results,
            "timestamp": time.time()
        }
    
    def get_last_results(self) -> Dict[str, Any]:
        """Get last health check results"""
        return dict(self._results)

class PipelineMonitor:
    """Complete pipeline monitoring system"""
    
    def __init__(self):
        self.metrics = MetricsCollector()
        self.performance = PerformanceMonitor(self.metrics)
        self.alerts = AlertManager(self.metrics)
        self.health_checks = HealthCheckManager()
        
        # Setup default alert thresholds
        self.alerts.set_threshold("memory_usage_mb", 1024)  # 1GB
        self.alerts.set_threshold("error_rate", 0.1)  # 10%
        self.alerts.set_threshold("processing_duration_p95", 300)  # 5 minutes
    
    async def record_pipeline_start(self, pipeline_id: str):
        """Record pipeline execution start"""
        await self.metrics.gauge("pipeline.active", 1.0, {"pipeline_id": pipeline_id})
        await self.performance.start_operation(pipeline_id, "pipeline")
    
    async def record_pipeline_end(self, pipeline_id: str, success: bool, documents_processed: int):
        """Record pipeline execution end"""
        await self.metrics.gauge("pipeline.active", 0.0, {"pipeline_id": pipeline_id})
        await self.performance.end_operation(pipeline_id, "pipeline", success)
        await self.performance.record_throughput("pipeline", documents_processed)
    
    async def record_collection_processing(self, collection_name: str, document_count: int, duration: float):
        """Record collection processing metrics"""
        tags = {"collection": collection_name}
        await self.metrics.counter("collections.processed", 1.0, tags)
        await self.metrics.counter("documents.processed", document_count, tags)
        await self.metrics.timing("collection.processing_duration", duration, tags)
    
    async def record_error(self, error_type: str, operation: str, collection: str = None):
        """Record error occurrence"""
        tags = {"error_type": error_type, "operation": operation}
        if collection:
            tags["collection"] = collection
        
        await self.metrics.counter("errors.total", 1.0, tags)
    
    def get_dashboard_data(self) -> Dict[str, Any]:
        """Get data for monitoring dashboard"""
        metrics = self.metrics.get_all_metrics()
        health_status = self.health_checks.get_last_results()
        
        return {
            "metrics": metrics,
            "health": health_status,
            "timestamp": time.time()
        }