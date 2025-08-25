"""Resilience utilities: Circuit breakers, retries, and fault tolerance"""

import asyncio
import logging
import time
from typing import Any, Callable, Optional, Dict, List
from functools import wraps
from enum import Enum
from dataclasses import dataclass, field
from contextlib import asynccontextmanager

logger = logging.getLogger(__name__)

class CircuitState(Enum):
    """Circuit breaker states"""
    CLOSED = "closed"
    OPEN = "open" 
    HALF_OPEN = "half_open"

@dataclass
class CircuitBreakerConfig:
    """Circuit breaker configuration"""
    failure_threshold: int = 5
    reset_timeout: int = 60
    half_open_max_calls: int = 3
    
@dataclass
class CircuitBreakerStats:
    """Circuit breaker statistics"""
    total_calls: int = 0
    successful_calls: int = 0
    failed_calls: int = 0
    consecutive_failures: int = 0
    last_failure_time: Optional[float] = None
    state_changes: List[str] = field(default_factory=list)

class CircuitBreaker:
    """Production-ready circuit breaker implementation"""
    
    def __init__(self, name: str, config: CircuitBreakerConfig):
        self.name = name
        self.config = config
        self.state = CircuitState.CLOSED
        self.stats = CircuitBreakerStats()
        self._lock = asyncio.Lock()
    
    async def __call__(self, func: Callable) -> Any:
        """Execute function with circuit breaker protection"""
        async with self._lock:
            # Check if circuit should be closed
            if self.state == CircuitState.OPEN:
                if self._should_attempt_reset():
                    self._transition_to_half_open()
                else:
                    raise CircuitBreakerOpenError(f"Circuit breaker {self.name} is OPEN")
            
            # Execute function
            try:
                result = await func()
                await self._on_success()
                return result
                
            except Exception as e:
                await self._on_failure(e)
                raise
    
    def _should_attempt_reset(self) -> bool:
        """Check if enough time has passed to attempt reset"""
        if self.stats.last_failure_time is None:
            return True
        
        time_since_failure = time.time() - self.stats.last_failure_time
        return time_since_failure >= self.config.reset_timeout
    
    def _transition_to_half_open(self):
        """Transition circuit breaker to half-open state"""
        self.state = CircuitState.HALF_OPEN
        self.stats.state_changes.append(f"OPEN -> HALF_OPEN at {time.time()}")
        logger.info(f"Circuit breaker {self.name} transitioned to HALF_OPEN")
    
    async def _on_success(self):
        """Handle successful function execution"""
        self.stats.total_calls += 1
        self.stats.successful_calls += 1
        self.stats.consecutive_failures = 0
        
        if self.state == CircuitState.HALF_OPEN:
            self.state = CircuitState.CLOSED
            self.stats.state_changes.append(f"HALF_OPEN -> CLOSED at {time.time()}")
            logger.info(f"Circuit breaker {self.name} transitioned to CLOSED")
    
    async def _on_failure(self, error: Exception):
        """Handle failed function execution"""
        self.stats.total_calls += 1
        self.stats.failed_calls += 1
        self.stats.consecutive_failures += 1
        self.stats.last_failure_time = time.time()
        
        if self.stats.consecutive_failures >= self.config.failure_threshold:
            self.state = CircuitState.OPEN
            self.stats.state_changes.append(f"{self.state.name} -> OPEN at {time.time()}")
            logger.warning(f"Circuit breaker {self.name} transitioned to OPEN after {self.stats.consecutive_failures} failures")
    
    def get_stats(self) -> Dict[str, Any]:
        """Get circuit breaker statistics"""
        success_rate = 0
        if self.stats.total_calls > 0:
            success_rate = self.stats.successful_calls / self.stats.total_calls
        
        return {
            "name": self.name,
            "state": self.state.value,
            "total_calls": self.stats.total_calls,
            "successful_calls": self.stats.successful_calls,
            "failed_calls": self.stats.failed_calls,
            "consecutive_failures": self.stats.consecutive_failures,
            "success_rate": success_rate,
            "last_failure_time": self.stats.last_failure_time,
            "state_changes": self.stats.state_changes[-10:]  # Last 10 state changes
        }

class CircuitBreakerOpenError(Exception):
    """Raised when circuit breaker is open"""
    pass

class RetryConfig:
    """Retry configuration"""
    
    def __init__(
        self,
        max_retries: int = 3,
        base_delay: float = 1.0,
        max_delay: float = 60.0,
        exponential_backoff: bool = True,
        jitter: bool = True
    ):
        self.max_retries = max_retries
        self.base_delay = base_delay
        self.max_delay = max_delay
        self.exponential_backoff = exponential_backoff
        self.jitter = jitter

async def retry_with_backoff(
    func: Callable,
    config: RetryConfig,
    retriable_exceptions: tuple = (Exception,),
    circuit_breaker: Optional[CircuitBreaker] = None
) -> Any:
    """Retry function with exponential backoff and optional circuit breaker"""
    
    last_exception = None
    
    for attempt in range(config.max_retries + 1):
        try:
            if circuit_breaker:
                return await circuit_breaker(func)
            else:
                return await func()
                
        except Exception as e:
            last_exception = e
            
            # Check if exception is retriable
            if not isinstance(e, retriable_exceptions):
                logger.error(f"Non-retriable exception occurred: {e}")
                raise
            
            # Don't retry on last attempt
            if attempt == config.max_retries:
                break
            
            # Calculate delay
            delay = config.base_delay
            if config.exponential_backoff:
                delay = min(config.base_delay * (2 ** attempt), config.max_delay)
            
            # Add jitter to prevent thundering herd
            if config.jitter:
                import random
                delay = delay * (0.5 + random.random() * 0.5)
            
            logger.warning(f"Attempt {attempt + 1} failed: {e}. Retrying in {delay:.2f} seconds...")
            await asyncio.sleep(delay)
    
    logger.error(f"All retry attempts failed. Last exception: {last_exception}")
    raise last_exception

def with_retry_and_circuit_breaker(
    retry_config: RetryConfig,
    circuit_breaker: Optional[CircuitBreaker] = None,
    retriable_exceptions: tuple = (Exception,)
):
    """Decorator for adding retry and circuit breaker to async functions"""
    
    def decorator(func: Callable):
        @wraps(func)
        async def wrapper(*args, **kwargs):
            async def execute():
                return await func(*args, **kwargs)
            
            return await retry_with_backoff(
                execute,
                retry_config,
                retriable_exceptions,
                circuit_breaker
            )
        
        return wrapper
    return decorator

class RateLimiter:
    """Token bucket rate limiter"""
    
    def __init__(self, rate: float, burst: int = 10):
        self.rate = rate  # tokens per second
        self.burst = burst  # maximum tokens in bucket
        self.tokens = burst
        self.last_update = time.time()
        self._lock = asyncio.Lock()
    
    async def acquire(self, tokens: int = 1) -> bool:
        """Acquire tokens from the bucket"""
        async with self._lock:
            now = time.time()
            elapsed = now - self.last_update
            
            # Add tokens based on elapsed time
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
            self.last_update = now
            
            # Check if enough tokens available
            if self.tokens >= tokens:
                self.tokens -= tokens
                return True
            
            return False
    
    async def wait_for_tokens(self, tokens: int = 1):
        """Wait until tokens are available"""
        while not await self.acquire(tokens):
            await asyncio.sleep(0.1)  # Wait 100ms before retrying

@asynccontextmanager
async def timeout_context(seconds: float):
    """Context manager for operation timeout"""
    try:
        async with asyncio.timeout(seconds):
            yield
    except asyncio.TimeoutError:
        logger.error(f"Operation timed out after {seconds} seconds")
        raise

class HealthCheck:
    """Health check utility"""
    
    def __init__(self, name: str):
        self.name = name
        self.last_check_time: Optional[float] = None
        self.is_healthy = True
        self.error_message: Optional[str] = None
    
    async def check(self, check_func: Callable) -> bool:
        """Perform health check"""
        try:
            await check_func()
            self.is_healthy = True
            self.error_message = None
            self.last_check_time = time.time()
            return True
            
        except Exception as e:
            self.is_healthy = False
            self.error_message = str(e)
            self.last_check_time = time.time()
            logger.error(f"Health check {self.name} failed: {e}")
            return False
    
    def get_status(self) -> Dict[str, Any]:
        """Get health check status"""
        return {
            "name": self.name,
            "healthy": self.is_healthy,
            "last_check": self.last_check_time,
            "error": self.error_message
        }

class ResourceMonitor:
    """Monitor system resources"""
    
    def __init__(self):
        self.start_time = time.time()
    
    def get_memory_usage_mb(self) -> float:
        """Get current memory usage in MB"""
        try:
            import psutil
            process = psutil.Process()
            return process.memory_info().rss / 1024 / 1024
        except ImportError:
            return 0.0
    
    def get_cpu_usage_percent(self) -> float:
        """Get current CPU usage percentage"""
        try:
            import psutil
            return psutil.cpu_percent()
        except ImportError:
            return 0.0
    
    def get_uptime_seconds(self) -> float:
        """Get application uptime in seconds"""
        return time.time() - self.start_time
    
    def get_stats(self) -> Dict[str, Any]:
        """Get resource statistics"""
        return {
            "memory_usage_mb": self.get_memory_usage_mb(),
            "cpu_usage_percent": self.get_cpu_usage_percent(),
            "uptime_seconds": self.get_uptime_seconds()
        }