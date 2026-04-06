"""Claude Code executor for running AI-powered tasks."""

from __future__ import annotations

import asyncio
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..utils.logger import get_logger
from ..utils.retry import retry_with_backoff, RetryConfig

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)


class ExecutionStatus(str, Enum):
    """Status of an execution attempt.

    Attributes:
        SUCCESS: Execution completed successfully
        FAILED: Execution failed
        TIMEOUT: Execution timed out
        CANCELLED: Execution was cancelled
    """

    SUCCESS = "success"
    FAILED = "failed"
    TIMEOUT = "timeout"
    CANCELLED = "cancelled"


@dataclass
class ExecutionResult:
    """Result of a Claude Code execution.

    Attributes:
        status: Execution status
        stdout: Standard output from the execution
        stderr: Standard error from the execution
        return_code: Process return code
        duration: Execution duration in seconds
        started_at: When execution started
        completed_at: When execution completed
        error: Error message if failed
        context: Execution context/information
    """

    status: ExecutionStatus
    stdout: str = ""
    stderr: str = ""
    return_code: int = 0
    duration: float = 0.0
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    context: dict[str, Any] = field(default_factory=dict)

    @property
    def is_success(self) -> bool:
        """Check if execution was successful."""
        return self.status == ExecutionStatus.SUCCESS

    def to_dict(self) -> dict[str, Any]:
        """Convert result to dictionary."""
        return {
            "status": self.status.value,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "return_code": self.return_code,
            "duration": self.duration,
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": (
                self.completed_at.isoformat() if self.completed_at else None
            ),
            "error": self.error,
            "context": self.context,
        }


@dataclass
class ExecutorConfig:
    """Configuration for Claude Code executor.

    Attributes:
        claude_path: Path to Claude Code CLI (default: 'claude')
        timeout: Execution timeout in seconds
        permission_mode: Permission mode for Claude Code
        max_retries: Maximum number of retries on failure
        retry_config: Retry configuration
    """

    claude_path: str = "claude"
    timeout: int = 120
    permission_mode: str = "bypassPermissions"
    max_retries: int = 3
    retry_config: RetryConfig | None = None

    def __post_init__(self) -> None:
        """Initialize default retry config if not provided."""
        if self.retry_config is None:
            self.retry_config = RetryConfig(
                max_attempts=self.max_retries,
                base_delay=1.0,
                exponential_base=2.0,
                retry_on=(Exception,),
            )


class ClaudeCodeExecutor:
    """Executor for running Claude Code CLI commands.

    This class provides a robust interface for executing Claude Code CLI
    with support for timeout, retries, and context injection.

    Example:
        executor = ClaudeCodeExecutor(ExecutorConfig(timeout=60))
        result = await executor.execute(
            "Write a hello world program",
            context={"language": "python"}
        )
        if result.is_success:
            print(result.stdout)
    """

    DEFAULT_COMMAND = ["--print"]

    def __init__(self, config: ExecutorConfig | None = None) -> None:
        """Initialize the executor.

        Args:
            config: Executor configuration
        """
        self.config = config or ExecutorConfig()
        self._logger = logger.bind(component="claude_executor")

    async def execute(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
        additional_args: list[str] | None = None,
    ) -> ExecutionResult:
        """Execute a prompt using Claude Code CLI.

        Args:
            prompt: The prompt/task to execute
            context: Optional context dictionary to inject
            additional_args: Optional additional CLI arguments

        Returns:
            ExecutionResult containing the outcome
        """
        started_at = datetime.now()
        context = context or {}

        self._logger.info(
            "execution_started",
            prompt_length=len(prompt),
            context_keys=list(context.keys()),
        )

        build_cmd = self._build_command(prompt, context, additional_args)

        try:
            proc = await asyncio.create_subprocess_exec(
                *build_cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                stdout_bytes, stderr_bytes = await asyncio.wait_for(
                    proc.communicate(),
                    timeout=self.config.timeout,
                )
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()

                return ExecutionResult(
                    status=ExecutionStatus.TIMEOUT,
                    stderr="Execution timed out",
                    started_at=started_at,
                    completed_at=datetime.now(),
                    error=f"Execution timed out after {self.config.timeout}s",
                )

            stdout = stdout_bytes.decode("utf-8", errors="replace")
            stderr = stderr_bytes.decode("utf-8", errors="replace")
            duration = (datetime.now() - started_at).total_seconds()

            if proc.returncode == 0:
                result = ExecutionResult(
                    status=ExecutionStatus.SUCCESS,
                    stdout=stdout,
                    stderr=stderr,
                    return_code=proc.returncode or 0,
                    duration=duration,
                    started_at=started_at,
                    completed_at=datetime.now(),
                    context=context,
                )
                self._logger.info(
                    "execution_completed",
                    duration=duration,
                    return_code=proc.returncode,
                )
                return result
            else:
                result = ExecutionResult(
                    status=ExecutionStatus.FAILED,
                    stdout=stdout,
                    stderr=stderr,
                    return_code=proc.returncode or 0,
                    duration=duration,
                    started_at=started_at,
                    completed_at=datetime.now(),
                    error=stderr or "Execution failed",
                    context=context,
                )
                self._logger.error(
                    "execution_failed",
                    return_code=proc.returncode,
                    stderr=stderr[:500],
                )
                return result

        except Exception as e:
            duration = (datetime.now() - started_at).total_seconds()
            self._logger.exception("execution_error", error=str(e))
            return ExecutionResult(
                status=ExecutionStatus.FAILED,
                error=str(e),
                duration=duration,
                started_at=started_at,
                completed_at=datetime.now(),
                context=context,
            )

    def _build_command(
        self,
        prompt: str,
        context: dict[str, Any],
        additional_args: list[str] | None,
    ) -> list[str]:
        """Build the Claude Code CLI command.

        Args:
            prompt: The prompt to execute
            context: Context dictionary
            additional_args: Additional CLI arguments

        Returns:
            List of command arguments
        """
        cmd = [self.config.claude_path] + self.DEFAULT_COMMAND

        cmd.append(f"--permission-mode={self.config.permission_mode}")

        if additional_args:
            cmd.extend(additional_args)

        cmd.append(f"--user={prompt}")

        if context:
            context_str = self._format_context(context)
            cmd.append(f"--context='{context_str}'")

        return cmd

    def _format_context(self, context: dict[str, Any]) -> str:
        """Format context dictionary for CLI.

        Args:
            context: Context dictionary

        Returns:
            Formatted context string
        """
        return str(context)

    def execute_with_retry(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
    ) -> ExecutionResult:
        """Execute with retry using the configured retry strategy.

        Args:
            prompt: The prompt/task to execute
            context: Optional context dictionary

        Returns:
            ExecutionResult from successful attempt or last failure
        """
        retry_decorator = retry_with_backoff(
            config=self.config.retry_config,
            logger_instance=self._logger,
        )

        async def _execute_with_retry() -> ExecutionResult:
            return await self.execute(prompt, context)

        decorated = retry_decorator(_execute_with_retry)
        return asyncio.run(decorated())

    def execute_sync(
        self,
        prompt: str,
        context: dict[str, Any] | None = None,
        additional_args: list[str] | None = None,
    ) -> ExecutionResult:
        """Synchronous version of execute.

        Args:
            prompt: The prompt/task to execute
            context: Optional context dictionary
            additional_args: Optional additional CLI arguments

        Returns:
            ExecutionResult
        """
        started_at = datetime.now()
        context = context or {}

        self._logger.info(
            "execution_started_sync",
            prompt_length=len(prompt),
        )

        build_cmd = self._build_command(prompt, context, additional_args)

        try:
            result = subprocess.run(
                build_cmd,
                capture_output=True,
                text=True,
                timeout=self.config.timeout,
            )

            duration = (datetime.now() - started_at).total_seconds()

            if result.returncode == 0:
                execution_result = ExecutionResult(
                    status=ExecutionStatus.SUCCESS,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    return_code=result.returncode or 0,
                    duration=duration,
                    started_at=started_at,
                    completed_at=datetime.now(),
                    context=context,
                )
            else:
                execution_result = ExecutionResult(
                    status=ExecutionStatus.FAILED,
                    stdout=result.stdout,
                    stderr=result.stderr,
                    return_code=result.returncode or 0,
                    duration=duration,
                    started_at=started_at,
                    completed_at=datetime.now(),
                    error=result.stderr or "Execution failed",
                    context=context,
                )

            return execution_result

        except subprocess.TimeoutExpired:
            duration = (datetime.now() - started_at).total_seconds()
            return ExecutionResult(
                status=ExecutionStatus.TIMEOUT,
                error=f"Execution timed out after {self.config.timeout}s",
                duration=duration,
                started_at=started_at,
                completed_at=datetime.now(),
                context=context,
            )
        except Exception as e:
            duration = (datetime.now() - started_at).total_seconds()
            return ExecutionResult(
                status=ExecutionStatus.FAILED,
                error=str(e),
                duration=duration,
                started_at=started_at,
                completed_at=datetime.now(),
                context=context,
            )


__all__ = [
    "ClaudeCodeExecutor",
    "ExecutionResult",
    "ExecutionStatus",
    "ExecutorConfig",
]
