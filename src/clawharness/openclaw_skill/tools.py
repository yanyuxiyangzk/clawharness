"""OpenClaw Skill Tools - MCP tool definitions for OpenClaw integration.

This module provides the tool definitions that can be exposed via MCP
protocol for external control of the workflow system.
"""

from __future__ import annotations

from typing import Any, TypeVar, Generic

from pydantic import BaseModel, Field

T = TypeVar("T")


class ToolResult(BaseModel, Generic[T]):
    """Standardized tool result wrapper."""

    success: bool
    data: T | None = None
    error: str | None = None


class StartWorkflowInput(BaseModel):
    """Input schema for start_workflow tool."""

    workflow_def: dict[str, Any] = Field(
        description="Workflow definition with nodes"
    )
    input_data: dict[str, Any] | None = Field(
        default=None,
        description="Optional input data for the workflow"
    )


class StartWorkflowOutput(BaseModel):
    """Output schema for start_workflow tool."""

    workflow_id: str
    status: str
    name: str
    started_at: str


class GetStatusInput(BaseModel):
    """Input schema for get_workflow_status tool."""

    workflow_id: str = Field(description="The workflow ID to query")


class GetStatusOutput(BaseModel):
    """Output schema for get_workflow_status tool."""

    workflow_id: str
    status: str
    current_node: str | None
    completed_nodes: list[str]
    failed_nodes: list[str]
    pending_nodes: list[str]


class PauseWorkflowInput(BaseModel):
    """Input schema for pause_workflow tool."""

    workflow_id: str = Field(description="The workflow ID to pause")


class ResumeWorkflowInput(BaseModel):
    """Input schema for resume_workflow tool."""

    workflow_id: str = Field(description="The workflow ID to resume")


class GetResultInput(BaseModel):
    """Input schema for get_workflow_result tool."""

    workflow_id: str = Field(description="The workflow ID to get result for")


class ListWorkflowsOutput(BaseModel):
    """Output schema for list_workflows tool."""

    workflows: list[dict[str, Any]]


TOOL_DEFINITIONS = [
    {
        "name": "start_workflow",
        "description": "Start a new workflow from a workflow definition",
        "input_schema": StartWorkflowInput,
        "output_schema": StartWorkflowOutput,
    },
    {
        "name": "get_workflow_status",
        "description": "Get the current status of a running workflow",
        "input_schema": GetStatusInput,
        "output_schema": GetStatusOutput,
    },
    {
        "name": "pause_workflow",
        "description": "Pause a running workflow",
        "input_schema": PauseWorkflowInput,
        "output_schema": GetStatusOutput,
    },
    {
        "name": "resume_workflow",
        "description": "Resume a paused workflow",
        "input_schema": ResumeWorkflowInput,
        "output_schema": GetStatusOutput,
    },
    {
        "name": "get_workflow_result",
        "description": "Get the final result of a completed workflow",
        "input_schema": GetResultInput,
        "output_schema": GetStatusOutput,
    },
    {
        "name": "list_workflows",
        "description": "List all registered workflows",
        "output_schema": ListWorkflowsOutput,
    },
]
