"""Workflow State - Pydantic models for workflow and node state."""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field


class NodeStatus(str, Enum):
    """Enumeration of possible node statuses."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    PAUSED = "paused"
    SKIPPED = "skipped"


class WorkflowStatus(str, Enum):
    """Enumeration of possible workflow statuses."""

    CREATED = "created"
    RUNNING = "running"
    PAUSED = "paused"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class NodeState(BaseModel):
    """State of a single workflow node."""

    node_id: str = Field(description="Unique identifier for the node")
    name: str = Field(description="Human-readable node name")
    status: NodeStatus = Field(default=NodeStatus.PENDING)
    action: str = Field(description="Action/prompt to execute")
    depends_on: list[str] = Field(default_factory=list)
    retry_count: int = Field(default=0)
    max_retries: int = Field(default=3)
    error: str | None = Field(default=None)
    result: Any = Field(default=None)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    checkpoint_name: str | None = Field(default=None)


class WorkflowState(BaseModel):
    """State of the entire workflow."""

    workflow_id: str = Field(description="Unique workflow identifier")
    name: str = Field(description="Workflow name")
    status: WorkflowStatus = Field(default=WorkflowStatus.CREATED)
    current_node: str | None = Field(default=None)
    nodes: dict[str, NodeState] = Field(default_factory=dict)
    input_data: dict[str, Any] = Field(default_factory=dict)
    result: Any = Field(default=None)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: datetime | None = Field(default=None)
    completed_at: datetime | None = Field(default=None)
    error: str | None = Field(default=None)

    def get_next_nodes(self) -> list[NodeState]:
        """Get all nodes that are ready to execute (all dependencies completed)."""
        ready_nodes = []
        for node in self.nodes.values():
            if node.status != NodeStatus.PENDING:
                continue
            deps_completed = all(
                self.nodes[dep_id].status == NodeStatus.COMPLETED
                for dep_id in node.depends_on
            )
            if deps_completed:
                ready_nodes.append(node)
        return ready_nodes

    def is_complete(self) -> bool:
        """Check if workflow is complete (all non-skipped nodes completed or failed)."""
        if self.status in (WorkflowStatus.COMPLETED, WorkflowStatus.FAILED, WorkflowStatus.CANCELLED):
            return True
        return all(
            n.status in (NodeStatus.COMPLETED, NodeStatus.FAILED, NodeStatus.SKIPPED)
            for n in self.nodes.values()
        )
