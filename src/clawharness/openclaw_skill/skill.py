"""OpenClaw Skill Layer - Control interface for workflow management.

This module provides the skill tools for starting, monitoring, pausing,
resuming workflows and retrieving results.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from enum import Enum
from typing import Any

import structlog

from clawharness.langgraph_workflow.workflow import WorkflowManager
from clawharness.langgraph_workflow.state import WorkflowState, NodeStatus

logger = structlog.get_logger()


class WorkflowRegistry:
    """In-memory registry for workflow instances."""

    def __init__(self) -> None:
        self._workflows: dict[str, WorkflowManager] = {}

    def register(self, workflow_id: str, workflow: WorkflowManager) -> None:
        self._workflows[workflow_id] = workflow

    def get(self, workflow_id: str) -> WorkflowManager | None:
        return self._workflows.get(workflow_id)

    def list_all(self) -> list[str]:
        return list(self._workflows.keys())

    def unregister(self, workflow_id: str) -> None:
        self._workflows.pop(workflow_id, None)


_registry = WorkflowRegistry()


def start_workflow(
    workflow_def: dict[str, Any],
    input_data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Start a new workflow from a workflow definition.

    Args:
        workflow_def: Dictionary containing workflow definition with nodes.
            Expected keys:
                - name: str - workflow name
                - nodes: list[dict] - list of node definitions
        input_data: Optional input data to pass to the workflow.

    Returns:
        Dictionary with workflow_id and initial status.

    Example:
        >>> workflow_def = {
        ...     "name": "demo",
        ...     "nodes": [
        ...         {"id": "step1", "action": "Write hello world"},
        ...     ]
        ... }
        >>> result = start_workflow(workflow_def, {"input": "test"})
    """
    workflow_id = str(uuid.uuid4())
    workflow_name = workflow_def.get("name", "unnamed_workflow")

    logger.info(
        "starting_workflow",
        workflow_id=workflow_id,
        workflow_name=workflow_name,
    )

    workflow = WorkflowManager(
        workflow_id=workflow_id,
        workflow_def=workflow_def,
        input_data=input_data or {},
    )

    _registry.register(workflow_id, workflow)

    workflow.start()

    return {
        "workflow_id": workflow_id,
        "status": "running",
        "name": workflow_name,
        "started_at": datetime.utcnow().isoformat(),
    }


def get_workflow_status(workflow_id: str) -> dict[str, Any] | None:
    """Get the current status of a workflow.

    Args:
        workflow_id: The unique identifier of the workflow.

    Returns:
        Dictionary with workflow status or None if not found.
    """
    workflow = _registry.get(workflow_id)
    if not workflow:
        logger.warning("workflow_not_found", workflow_id=workflow_id)
        return None

    state = workflow.get_state()

    return {
        "workflow_id": workflow_id,
        "status": state.status.value,
        "current_node": state.current_node,
        "completed_nodes": [
            n.node_id for n in state.nodes.values() if n.status == NodeStatus.COMPLETED
        ],
        "failed_nodes": [
            n.node_id for n in state.nodes.values() if n.status == NodeStatus.FAILED
        ],
        "pending_nodes": [
            n.node_id for n in state.nodes.values() if n.status == NodeStatus.PENDING
        ],
    }


def pause_workflow(workflow_id: str) -> dict[str, Any] | None:
    """Pause a running workflow.

    Args:
        workflow_id: The unique identifier of the workflow.

    Returns:
        Dictionary with pause confirmation or None if not found.
    """
    workflow = _registry.get(workflow_id)
    if not workflow:
        logger.warning("workflow_not_found", workflow_id=workflow_id)
        return None

    logger.info("pausing_workflow", workflow_id=workflow_id)
    workflow.pause()

    return {
        "workflow_id": workflow_id,
        "status": "paused",
        "paused_at": datetime.utcnow().isoformat(),
    }


def resume_workflow(workflow_id: str) -> dict[str, Any] | None:
    """Resume a paused workflow from its checkpoint.

    Args:
        workflow_id: The unique identifier of the workflow.

    Returns:
        Dictionary with resume confirmation or None if not found.
    """
    workflow = _registry.get(workflow_id)
    if not workflow:
        logger.warning("workflow_not_found", workflow_id=workflow_id)
        return None

    logger.info("resuming_workflow", workflow_id=workflow_id)
    workflow.resume()

    return {
        "workflow_id": workflow_id,
        "status": "running",
        "resumed_at": datetime.utcnow().isoformat(),
    }


def get_workflow_result(workflow_id: str) -> dict[str, Any] | None:
    """Get the final result of a completed workflow.

    Args:
        workflow_id: The unique identifier of the workflow.

    Returns:
        Dictionary with workflow result or None if not found/not completed.
    """
    workflow = _registry.get(workflow_id)
    if not workflow:
        logger.warning("workflow_not_found", workflow_id=workflow_id)
        return None

    state = workflow.get_state()

    if state.status != NodeStatus.COMPLETED:
        return {
            "workflow_id": workflow_id,
            "status": state.status.value,
            "result": None,
        }

    return {
        "workflow_id": workflow_id,
        "status": "completed",
        "result": state.result,
        "completed_at": state.completed_at.isoformat() if state.completed_at else None,
    }


def list_workflows() -> list[dict[str, Any]]:
    """List all registered workflows.

    Returns:
        List of workflow summary dictionaries.
    """
    workflows = []
    for workflow_id in _registry.list_all():
        workflow = _registry.get(workflow_id)
        if workflow:
            state = workflow.get_state()
            workflows.append({
                "workflow_id": workflow_id,
                "status": state.status.value,
                "current_node": state.current_node,
            })
    return workflows
