"""Retry utilities with exponential backoff."""

from __future__ import annotations

import asyncio
import functools
from typing import TYPE_CHECKING, Any, Callable, TypeVar, ParamSpec

from dataclasses import dataclass, field

from .logger import get_logger

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)

P = ParamSpec("P")
T = TypeVar("T")


@dataclass
class RetryConfig:
    """Configuration for retry behavior.

    Attributes:
        max_attempts: Maximum number of retry attempts
        base_delay: Initial delay between retries in seconds
        max_delay: Maximum delay between retries in seconds
        exponential_base: Base for exponential backoff calculation
        retry_on: Tuple of exception types to retry on
    """

    max_attempts: int = 3
    base_delay: float = 1.0
    max_delay: float = 60.0
    exponential_base: float = 2.0
    retry_on: tuple[type[Exception], ...] = (Exception,)


@dataclass
class RetryState:
    """State tracking for retry operations.

    Attributes:
        attempt: Current attempt number (1-indexed)
        last_exception: The last exception that was raised
        total_delay: Total accumulated delay so far
    """

    attempt: int = 0
    last_exception: Exception | None = None
    total_delay: float = 0.0


def retry_with_backoff(
    config: RetryConfig | None = None,
    logger_instance: Any | None = None,
) -> Callable[[Callable[P, T]], Callable[P, T]]:
    """Decorator that retries a function with exponential backoff.

    Args:
        config: Retry configuration
        logger_instance: Optional logger to use for logging retries

    Returns:
        Decorated function with retry behavior

    Example:
        @retry_with_backoff(RetryConfig(max_attempts=3, base_delay=0.5))
        async def unreliable_operation():
            await some_async_call()
    """
    if config is None:
        config = RetryConfig()

    log = logger_instance or logger

    def decorator(func: Callable[P, T]) -> Callable[P, T]:
        if asyncio.iscoroutinefunction(func):

            @functools.wraps(func)
            async def async_wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
                state = RetryState()

                while state.attempt < config.max_attempts:
                    state.attempt += 1
                    try:
                        return await func(*args, **kwargs)
                    except config.retry_on as e:
                        state.last_exception = e

                        if state.attempt >= config.max_attempts:
                            log.error(
                                "retry_exhausted",
                                function=func.__name__,
                                attempts=state.attempt,
                                last_error=str(e),
                            )
                            raise

                        delay = min(
                            config.base_delay
                            * (config.exponential_base ** (state.attempt - 1)),
                            config.max_delay,
                        )
                        state.total_delay += delay

                        log.warning(
                            "retry_attempt",
                            function=func.__name__,
                            attempt=state.attempt,
                            max_attempts=config.max_attempts,
                            delay=delay,
                            error=str(e),
                        )

                        await asyncio.sleep(delay)

                # Should not reach here, but mypy needs this
                raise state.last_exception or RuntimeError(
                    "Retry logic error"
                )

            return async_wrapper  # type: ignore

        else:

            @functools.wraps(func)
            def sync_wrapper(*args: P.args, **kwargs: P.kwargs) -> T:
                import time

                state = RetryState()

                while state.attempt < config.max_attempts:
                    state.attempt += 1
                    try:
                        return func(*args, **kwargs)
                    except config.retry_on as e:
                        state.last_exception = e

                        if state.attempt >= config.max_attempts:
                            log.error(
                                "retry_exhausted",
                                function=func.__name__,
                                attempts=state.attempt,
                                last_error=str(e),
                            )
                            raise

                        delay = min(
                            config.base_delay
                            * (config.exponential_base ** (state.attempt - 1)),
                            config.max_delay,
                        )
                        state.total_delay += delay

                        log.warning(
                            "retry_attempt",
                            function=func.__name__,
                            attempt=state.attempt,
                            max_attempts=config.max_attempts,
                            delay=delay,
                            error=str(e),
                        )

                        time.sleep(delay)

                raise state.last_exception or RuntimeError("Retry logic error")

            return sync_wrapper  # type: ignore

    return decorator


class ExponentialBackoff:
    """Exponential backoff calculator for retry delays.

    Attributes:
        base_delay: Initial delay in seconds.
        exponential_base: Multiplier for each subsequent delay.
        max_delay: Maximum delay cap in seconds.
    """

    def __init__(
        self,
        base_delay: float = 1.0,
        exponential_base: float = 2.0,
        max_delay: float = 60.0,
    ) -> None:
        """Initialize exponential backoff calculator.

        Args:
            base_delay: Initial delay in seconds.
            exponential_base: Multiplier for each subsequent delay.
            max_delay: Maximum delay cap in seconds.
        """
        self.base_delay = base_delay
        self.exponential_base = exponential_base
        self.max_delay = max_delay

    def get_delay(self, attempt: int) -> float:
        """Calculate delay for a given attempt number.

        Args:
            attempt: Zero-indexed attempt number.

        Returns:
            Delay in seconds, capped at max_delay.
        """
        delay = self.base_delay * (self.exponential_base ** attempt)
        return min(delay, self.max_delay)

    @classmethod
    def from_config(cls, config: RetryConfig) -> ExponentialBackoff:
        """Create backoff from RetryConfig.

        Args:
            config: Retry configuration.

        Returns:
            ExponentialBackoff instance.
        """
        return cls(
            base_delay=config.base_delay,
            exponential_base=config.exponential_base,
            max_delay=config.max_delay,
        )


__all__ = [
    "retry_with_backoff",
    "RetryConfig",
    "RetryState",
    "ExponentialBackoff",
]
