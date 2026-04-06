"""Workflow Nodes - DAG node definitions for different control flow patterns."""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any, Callable

from pydantic import BaseModel, Field


class RetryConfig(BaseModel):
    """Configuration for node retry behavior."""

    max_attempts: int = Field(default=3, description="Maximum retry attempts")
    base_delay: float = Field(default=1.0, description="Base delay in seconds")
    exponential_base: float = Field(default=2.0, description="Exponential backoff base")
    max_delay: float = Field(default=60.0, description="Maximum delay in seconds")


class CheckpointConfig(BaseModel):
    """Configuration for node checkpointing."""

    enabled: bool = Field(default=True, description="Enable checkpointing")
    name: str | None = Field(default=None, description="Custom checkpoint name")


class WorkflowNode(BaseModel):
    """Base workflow node definition."""

    id: str = Field(description="Unique node identifier")
    name: str = Field(description="Human-readable node name")
    action: str = Field(description="Action/prompt to execute")
    depends_on: list[str] = Field(default_factory=list, description="Node IDs this depends on")
    retry_config: RetryConfig = Field(default_factory=RetryConfig)
    checkpoint_config: CheckpointConfig = Field(default_factory=CheckpointConfig)
    on_success: str | None = Field(default=None, description="Next node on success")
    on_failure: str | None = Field(default=None, description="Next node on failure")


class BranchCondition(BaseModel):
    """Condition for a branch in if-else control flow."""

    expression: str = Field(description="Python expression to evaluate")
    target_node: str = Field(description="Node ID to execute if condition is true")


class BranchNode(WorkflowNode):
    """If-else branch node for conditional execution."""

    branches: list[BranchCondition] = Field(
        default_factory=list,
        description="List of branch conditions evaluated in order"
    )
    default_branch: str | None = Field(
        default=None,
        description="Node ID for default branch if no conditions match"
    )

    def evaluate_condition(self, context: dict[str, Any]) -> str | None:
        """Evaluate branch conditions and return target node ID.

        Args:
            context: Execution context with variables for condition evaluation.

        Returns:
            Node ID of the matching branch, or default_branch if no match.
        """
        for branch in self.branches:
            try:
                result = eval(branch.expression, {"__builtins__": {}}, context)
                if result:
                    return branch.target_node
            except Exception:
                continue
        return self.default_branch


class LoopNode(WorkflowNode):
    """For/while loop node for iterative execution."""

    loop_type: str = Field(description="'for' or 'while'")
    variable: str = Field(description="Loop variable name")
    iterable: list[Any] | None = Field(default=None, description="For loop iterable")
    condition: str | None = Field(default=None, description="While loop condition")
    max_iterations: int = Field(default=100, description="Maximum loop iterations")


class NodeFactory:
    """Factory for creating workflow nodes from definitions."""

    @staticmethod
    def from_dict(data: dict[str, Any]) -> WorkflowNode | BranchNode | LoopNode:
        """Create appropriate node type from dictionary definition.

        Args:
            data: Node definition dictionary.

        Returns:
            WorkflowNode, BranchNode, or LoopNode instance.
        """
        node_type = data.get("type", "default")

        if node_type == "branch":
            return BranchNode(**data)
        elif node_type == "loop":
            return LoopNode(**data)
        else:
            return WorkflowNode(**data)

    @staticmethod
    def build_dag(nodes: list[dict[str, Any]]) -> dict[str, WorkflowNode]:
        """Build a DAG from a list of node definitions.

        Args:
            nodes: List of node definition dictionaries.

        Returns:
            Dictionary mapping node ID to WorkflowNode instance.
        """
        dag = {}
        for node_def in nodes:
            node = NodeFactory.from_dict(node_def)
            dag[node.id] = node
        return dag
