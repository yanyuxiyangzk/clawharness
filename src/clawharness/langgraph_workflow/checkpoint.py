"""Checkpoint Manager - State persistence for workflow recovery."""

from __future__ import annotations

import json
import os
from abc import ABC, abstractmethod
from pathlib import Path
from typing import Any

import structlog

from clawharness.langgraph_workflow.state import WorkflowState

logger = structlog.get_logger()


class CheckpointBackend(ABC):
    """Abstract base class for checkpoint storage backends."""

    @abstractmethod
    def save(self, workflow_id: str, step_id: str, name: str, state: WorkflowState) -> None:
        """Save workflow state to a checkpoint."""
        pass

    @abstractmethod
    def load(self, workflow_id: str, step_id: str, name: str) -> WorkflowState | None:
        """Load workflow state from a checkpoint."""
        pass

    @abstractmethod
    def list_checkpoints(self, workflow_id: str) -> list[str]:
        """List all checkpoints for a workflow."""
        pass

    @abstractmethod
    def delete(self, workflow_id: str, step_id: str, name: str) -> None:
        """Delete a specific checkpoint."""
        pass


class FileCheckpointBackend(CheckpointBackend):
    """File-based checkpoint storage backend."""

    def __init__(self, base_path: str = "./checkpoints") -> None:
        self.base_path = Path(base_path)

    def _get_checkpoint_path(self, workflow_id: str, step_id: str, name: str) -> Path:
        """Get the file path for a checkpoint."""
        return self.base_path / workflow_id / step_id / f"{name}.json"

    def save(self, workflow_id: str, step_id: str, name: str, state: WorkflowState) -> None:
        """Save workflow state to a JSON file."""
        path = self._get_checkpoint_path(workflow_id, step_id, name)
        path.parent.mkdir(parents=True, exist_ok=True)

        with open(path, "w", encoding="utf-8") as f:
            json.dump(state.model_dump(mode="json"), f, indent=2, default=str)

        logger.debug("checkpoint_saved", path=str(path))

    def load(self, workflow_id: str, step_id: str, name: str) -> WorkflowState | None:
        """Load workflow state from a JSON file."""
        path = self._get_checkpoint_path(workflow_id, step_id, name)

        if not path.exists():
            logger.debug("checkpoint_not_found", path=str(path))
            return None

        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)

        return WorkflowState(**data)

    def list_checkpoints(self, workflow_id: str) -> list[str]:
        """List all checkpoint directories for a workflow."""
        workflow_dir = self.base_path / workflow_id

        if not workflow_dir.exists():
            return []

        checkpoints = []
        for step_dir in workflow_dir.iterdir():
            if step_dir.is_dir():
                checkpoints.append(step_dir.name)
        return checkpoints

    def delete(self, workflow_id: str, step_id: str, name: str) -> None:
        """Delete a specific checkpoint file."""
        path = self._get_checkpoint_path(workflow_id, step_id, name)
        if path.exists():
            path.unlink()
            logger.debug("checkpoint_deleted", path=str(path))


class RedisCheckpointBackend(CheckpointBackend):
    """Redis-based checkpoint storage backend."""

    def __init__(self, redis_url: str = "redis://localhost:6379/0") -> None:
        try:
            import redis
        except ImportError:
            raise ImportError("redis package is required for RedisCheckpointBackend")

        self.redis = redis.from_url(redis_url)
        self.prefix = "clawharness:checkpoint"

    def _get_key(self, workflow_id: str, step_id: str, name: str) -> str:
        return f"{self.prefix}:{workflow_id}:{step_id}:{name}"

    def save(self, workflow_id: str, step_id: str, name: str, state: WorkflowState) -> None:
        """Save workflow state to Redis."""
        key = self._get_key(workflow_id, step_id, name)
        self.redis.set(key, state.model_dump_json())

    def load(self, workflow_id: str, step_id: str, name: str) -> WorkflowState | None:
        """Load workflow state from Redis."""
        key = self._get_key(workflow_id, step_id, name)
        data = self.redis.get(key)

        if data is None:
            return None

        return WorkflowState.model_validate_json(data)

    def list_checkpoints(self, workflow_id: str) -> list[str]:
        """List all step IDs with checkpoints for a workflow."""
        pattern = f"{self.prefix}:{workflow_id}:*"
        keys = self.redis.keys(pattern)

        steps = set()
        for key in keys:
            parts = key.decode().split(":")
            if len(parts) >= 3:
                steps.add(parts[2])
        return list(steps)

    def delete(self, workflow_id: str, step_id: str, name: str) -> None:
        """Delete a specific checkpoint from Redis."""
        key = self._get_key(workflow_id, step_id, name)
        self.redis.delete(key)


class CheckpointManager:
    """Manager for workflow state checkpointing."""

    def __init__(
        self,
        backend: CheckpointBackend | str = "file",
        backend_config: dict[str, Any] | None = None,
    ) -> None:
        """Initialize checkpoint manager.

        Args:
            backend: Backend instance or "file"/"redis" string.
            backend_config: Configuration dict for backend initialization.
        """
        if isinstance(backend, str):
            config = backend_config or {}
            if backend == "file":
                self.backend = FileCheckpointBackend(
                    base_path=config.get("file_path", "./checkpoints")
                )
            elif backend == "redis":
                self.backend = RedisCheckpointBackend(
                    redis_url=config.get("redis_url", "redis://localhost:6379/0")
                )
            else:
                raise ValueError(f"Unknown backend type: {backend}")
        else:
            self.backend = backend

    def save_checkpoint(
        self,
        workflow_id: str,
        step_id: str,
        checkpoint_name: str,
        state: WorkflowState,
    ) -> None:
        """Save a checkpoint for a workflow step.

        Args:
            workflow_id: Workflow identifier.
            step_id: Step/node identifier.
            checkpoint_name: Name for this checkpoint.
            state: Current workflow state.
        """
        self.backend.save(workflow_id, step_id, checkpoint_name, state)

    def load_checkpoint(
        self,
        workflow_id: str,
        step_id: str,
        checkpoint_name: str,
    ) -> WorkflowState | None:
        """Load a checkpoint for a workflow step.

        Args:
            workflow_id: Workflow identifier.
            step_id: Step/node identifier.
            checkpoint_name: Name for this checkpoint.

        Returns:
            WorkflowState if checkpoint exists, None otherwise.
        """
        return self.backend.load(workflow_id, step_id, checkpoint_name)

    def get_latest_checkpoint(self, workflow_id: str) -> WorkflowState | None:
        """Get the most recent checkpoint for a workflow.

        Args:
            workflow_id: Workflow identifier.

        Returns:
            Most recent WorkflowState or None.
        """
        checkpoints = self.backend.list_checkpoints(workflow_id)
        if not checkpoints:
            return None

        # Try to load from each step in order
        for step_id in checkpoints:
            state = self.backend.load(workflow_id, step_id, "final")
            if state:
                return state
        return None

    def has_checkpoint(self, workflow_id: str, step_id: str) -> bool:
        """Check if a checkpoint exists for a specific step.

        Args:
            workflow_id: Workflow identifier.
            step_id: Step/node identifier.

        Returns:
            True if checkpoint exists.
        """
        checkpoints = self.backend.list_checkpoints(workflow_id)
        return step_id in checkpoints
