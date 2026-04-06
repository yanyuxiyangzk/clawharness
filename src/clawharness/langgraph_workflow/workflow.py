"""Workflow Manager - Main LangGraph workflow orchestration engine."""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any

import structlog

from clawharness.executor.claude_code import ClaudeCodeExecutor
from clawharness.langgraph_workflow.checkpoint import CheckpointManager
from clawharness.langgraph_workflow.nodes import NodeFactory, WorkflowNode
from clawharness.langgraph_workflow.state import (
    NodeState,
    NodeStatus,
    WorkflowState,
    WorkflowStatus,
)
from clawharness.utils.retry import ExponentialBackoff
from clawharness.utils.logger import get_logger

logger = get_logger(__name__)


class WorkflowManager:
    """Main workflow manager that orchestrates DAG execution via LangGraph."""

    def __init__(
        self,
        workflow_id: str,
        workflow_def: dict[str, Any],
        input_data: dict[str, Any] | None = None,
        checkpoint_manager: CheckpointManager | None = None,
        executor: ClaudeCodeExecutor | None = None,
    ) -> None:
        """Initialize workflow manager.

        Args:
            workflow_id: Unique workflow identifier.
            workflow_def: Workflow definition dictionary with nodes.
            input_data: Optional input data for the workflow.
            checkpoint_manager: Optional checkpoint manager for persistence.
            executor: Optional Claude Code executor.
        """
        self.workflow_id = workflow_id
        self.workflow_def = workflow_def
        self._lock = threading.RLock()

        self._checkpoint_manager = checkpoint_manager or CheckpointManager()
        self._executor = executor or ClaudeCodeExecutor()

        self._state: WorkflowState = self._initialize_state(input_data or {})
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()

    def _initialize_state(self, input_data: dict[str, Any]) -> WorkflowState:
        """Initialize workflow state from definition.

        Args:
            input_data: Workflow input data.

        Returns:
            Initial WorkflowState.
        """
        nodes = {}
        node_defs = self.workflow_def.get("nodes", [])

        for node_def in node_defs:
            node = NodeFactory.from_dict(node_def)
            nodes[node.id] = NodeState(
                node_id=node.id,
                name=node.name,
                action=node.action,
                depends_on=node.depends_on,
                max_retries=node.retry_config.max_attempts,
                checkpoint_name=node.checkpoint_config.name or node.id,
            )

        return WorkflowState(
            workflow_id=self.workflow_id,
            name=self.workflow_def.get("name", "unnamed_workflow"),
            status=WorkflowStatus.CREATED,
            nodes=nodes,
            input_data=input_data,
        )

    @property
    def state(self) -> WorkflowState:
        """Get current workflow state."""
        with self._lock:
            return self._state

    def get_state(self) -> WorkflowState:
        """Get a copy of current workflow state."""
        return self.state.model_copy(deep=True)

    def start(self) -> None:
        """Start the workflow execution in a background thread."""
        with self._lock:
            if self._state.status == WorkflowStatus.RUNNING:
                logger.warning("workflow_already_running", workflow_id=self.workflow_id)
                return

            self._state.status = WorkflowStatus.RUNNING
            self._state.started_at = datetime.utcnow()
            self._pause_event.clear()
            self._stop_event.clear()

            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

            logger.info("workflow_started", workflow_id=self.workflow_id)

    def pause(self) -> None:
        """Pause workflow execution."""
        with self._lock:
            if self._state.status != WorkflowStatus.RUNNING:
                logger.warning("workflow_not_running", workflow_id=self.workflow_id)
                return

            self._state.status = WorkflowStatus.PAUSED
            self._pause_event.set()

            # Save checkpoint on pause
            self._save_checkpoint("pause")

            logger.info("workflow_paused", workflow_id=self.workflow_id)

    def resume(self) -> None:
        """Resume a paused workflow from checkpoint."""
        with self._lock:
            if self._state.status != WorkflowStatus.PAUSED:
                logger.warning("workflow_not_paused", workflow_id=self.workflow_id)
                return

            # Try to restore from checkpoint
            saved_state = self._checkpoint_manager.get_latest_checkpoint(self.workflow_id)
            if saved_state:
                self._state = saved_state

            self._state.status = WorkflowStatus.RUNNING
            self._pause_event.clear()

            # Restart execution thread
            self._thread = threading.Thread(target=self._run, daemon=True)
            self._thread.start()

            logger.info("workflow_resumed", workflow_id=self.workflow_id)

    def stop(self) -> None:
        """Stop workflow execution."""
        with self._lock:
            self._stop_event.set()
            self._state.status = WorkflowStatus.CANCELLED

            logger.info("workflow_stopped", workflow_id=self.workflow_id)

    def _run(self) -> None:
        """Main execution loop (runs in background thread)."""
        try:
            while not self._stop_event.is_set():
                if self._pause_event.is_set():
                    self._stop_event.wait(timeout=0.1)
                    continue

                ready_nodes = self._get_next_executable_nodes()
                if not ready_nodes:
                    break

                for node in ready_nodes:
                    if self._stop_event.is_set() or self._pause_event.is_set():
                        break

                    self._execute_node(node)

            if not self._pause_event.is_set():
                self._finalize()

        except Exception as e:
            logger.error("workflow_execution_error", workflow_id=self.workflow_id, error=str(e))
            with self._lock:
                self._state.status = WorkflowStatus.FAILED
                self._state.error = str(e)

    def _get_next_executable_nodes(self) -> list[NodeState]:
        """Get nodes that are ready to execute."""
        with self._lock:
            if self._state.status not in (WorkflowStatus.RUNNING, WorkflowStatus.PAUSED):
                return []

            ready = []
            for node in self._state.nodes.values():
                if node.status != NodeStatus.PENDING:
                    continue

                deps_met = all(
                    self._state.nodes[dep_id].status == NodeStatus.COMPLETED
                    for dep_id in node.depends_on
                )
                if deps_met:
                    ready.append(node)

            return ready

    def _execute_node(self, node: NodeState) -> None:
        """Execute a single workflow node.

        Args:
            node: NodeState to execute.
        """
        with self._lock:
            node.status = NodeStatus.RUNNING
            node.started_at = datetime.utcnow()
            self._state.current_node = node.node_id

        logger.info("executing_node", workflow_id=self.workflow_id, node_id=node.node_id)

        backoff = ExponentialBackoff(
            base_delay=1.0,
            exponential_base=2.0,
            max_delay=60.0,
        )

        last_error = None
        for attempt in range(node.max_retries):
            try:
                result = self._executor.execute(
                    prompt=node.action,
                    context=self._state.input_data,
                )

                with self._lock:
                    node.status = NodeStatus.COMPLETED
                    node.completed_at = datetime.utcnow()
                    node.result = result
                    node.retry_count = attempt

                self._save_checkpoint(node.node_id)
                logger.info(
                    "node_completed",
                    workflow_id=self.workflow_id,
                    node_id=node.node_id,
                    attempt=attempt,
                )
                return

            except Exception as e:
                last_error = e
                logger.warning(
                    "node_execution_failed",
                    workflow_id=self.workflow_id,
                    node_id=node.node_id,
                    attempt=attempt,
                    error=str(e),
                )

                if attempt < node.max_retries - 1:
                    delay = backoff.get_delay(attempt)
                    self._pause_event.wait(timeout=delay)

        # All retries exhausted
        with self._lock:
            node.status = NodeStatus.FAILED
            node.error = str(last_error)
            node.completed_at = datetime.utcnow()

        self._save_checkpoint(node.node_id)
        logger.error(
            "node_failed",
            workflow_id=self.workflow_id,
            node_id=node.node_id,
            error=str(last_error),
        )

    def _save_checkpoint(self, step_id: str) -> None:
        """Save current state as checkpoint.

        Args:
            step_id: Step identifier for checkpoint naming.
        """
        with self._lock:
            self._checkpoint_manager.save_checkpoint(
                workflow_id=self.workflow_id,
                step_id=step_id,
                checkpoint_name="final",
                state=self._state,
            )

    def _finalize(self) -> None:
        """Finalize workflow execution."""
        with self._lock:
            if all(
                n.status == NodeStatus.COMPLETED
                for n in self._state.nodes.values()
            ):
                self._state.status = WorkflowStatus.COMPLETED
                self._state.result = {
                    n.node_id: n.result for n in self._state.nodes.values()
                }
            else:
                failed = [
                    n.node_id for n in self._state.nodes.values()
                    if n.status == NodeStatus.FAILED
                ]
                self._state.status = WorkflowStatus.FAILED
                self._state.error = f"Failed nodes: {', '.join(failed)}"

            self._state.completed_at = datetime.utcnow()

        self._save_checkpoint("final")
        logger.info("workflow_finalized", workflow_id=self.workflow_id, status=self._state.status)
