"""Unit tests for ClawHarness workflow framework.

Tests cover:
- Breakpoint resume functionality
- Exception retry mechanism
- Multi-branch workflow execution
"""

import json
import tempfile
from datetime import datetime
from pathlib import Path

import pytest

from clawharness.langgraph_workflow.state import (
    NodeState,
    NodeStatus,
    WorkflowState,
    WorkflowStatus,
)
from clawharness.langgraph_workflow.nodes import (
    BranchNode,
    BranchCondition,
    LoopNode,
    NodeFactory,
    RetryConfig,
    WorkflowNode,
)
from clawharness.langgraph_workflow.checkpoint import (
    CheckpointManager,
    FileCheckpointBackend,
)
from clawharness.utils.retry import ExponentialBackoff, RetryConfig as UtilRetryConfig


class TestBreakpointResume:
    """Test breakpoint resume functionality."""

    def test_checkpoint_save_and_load(self, tmp_path: Path) -> None:
        """Test that checkpoints can be saved and loaded correctly."""
        backend = FileCheckpointBackend(base_path=str(tmp_path))
        manager = CheckpointManager(backend=backend)

        state = WorkflowState(
            workflow_id="test-workflow-1",
            name="Test Workflow",
            status=WorkflowStatus.RUNNING,
            nodes={
                "node1": NodeState(
                    node_id="node1",
                    name="Node 1",
                    action="Do something",
                    status=NodeStatus.COMPLETED,
                ),
            },
        )

        manager.save_checkpoint("test-workflow-1", "node1", "after_node1", state)

        loaded = manager.load_checkpoint("test-workflow-1", "node1", "after_node1")
        assert loaded is not None
        assert loaded.workflow_id == "test-workflow-1"
        assert loaded.status == WorkflowStatus.RUNNING
        assert "node1" in loaded.nodes
        assert loaded.nodes["node1"].status == NodeStatus.COMPLETED

    def test_skip_completed_nodes(self, tmp_path: Path) -> None:
        """Test that completed nodes are skipped when resuming."""
        backend = FileCheckpointBackend(base_path=str(tmp_path))
        manager = CheckpointManager(backend=backend)

        state = WorkflowState(
            workflow_id="test-workflow-2",
            name="Test Workflow",
            status=WorkflowStatus.RUNNING,
            nodes={
                "node1": NodeState(
                    node_id="node1",
                    name="Node 1",
                    action="Do something",
                    status=NodeStatus.COMPLETED,
                ),
                "node2": NodeState(
                    node_id="node2",
                    name="Node 2",
                    action="Do next thing",
                    depends_on=["node1"],
                    status=NodeStatus.PENDING,
                ),
            },
        )

        manager.save_checkpoint("test-workflow-2", "node2", "ready_to_resume", state)

        loaded = manager.load_checkpoint("test-workflow-2", "node2", "ready_to_resume")
        assert loaded is not None

        ready_nodes = loaded.get_next_nodes()
        assert len(ready_nodes) == 1
        assert ready_nodes[0].node_id == "node2"

    def test_has_checkpoint(self, tmp_path: Path) -> None:
        """Test checkpoint existence check."""
        backend = FileCheckpointBackend(base_path=str(tmp_path))
        manager = CheckpointManager(backend=backend)

        state = WorkflowState(
            workflow_id="test-workflow-3",
            name="Test Workflow",
        )

        assert not manager.has_checkpoint("test-workflow-3", "node1")

        manager.save_checkpoint("test-workflow-3", "node1", "checkpoint1", state)

        assert manager.has_checkpoint("test-workflow-3", "node1")


class TestExceptionRetry:
    """Test exception retry mechanism."""

    def test_exponential_backoff_delay(self) -> None:
        """Test exponential backoff calculation."""
        backoff = ExponentialBackoff(
            base_delay=1.0,
            exponential_base=2.0,
            max_delay=60.0,
        )

        assert backoff.get_delay(0) == 1.0
        assert backoff.get_delay(1) == 2.0
        assert backoff.get_delay(2) == 4.0
        assert backoff.get_delay(3) == 8.0
        assert backoff.get_delay(10) == 60.0

    def test_exponential_backoff_max_delay(self) -> None:
        """Test that exponential backoff respects max delay."""
        backoff = ExponentialBackoff(
            base_delay=10.0,
            exponential_base=2.0,
            max_delay=30.0,
        )

        assert backoff.get_delay(0) == 10.0
        assert backoff.get_delay(1) == 20.0
        assert backoff.get_delay(2) == 30.0
        assert backoff.get_delay(3) == 30.0
        assert backoff.get_delay(100) == 30.0

    def test_retry_config_max_attempts(self) -> None:
        """Test retry config respects max attempts."""
        config = UtilRetryConfig(
            max_attempts=5,
            base_delay=0.1,
            exponential_base=2.0,
        )

        assert config.max_attempts == 5

        backoff = ExponentialBackoff.from_config(config)
        assert backoff.get_delay(0) == 0.1
        assert backoff.get_delay(4) == pytest.approx(1.6, rel=0.01)


class TestMultiBranch:
    """Test multi-branch workflow execution."""

    def test_branch_node_evaluation(self) -> None:
        """Test branch node condition evaluation."""
        branch_node = BranchNode(
            id="decision",
            name="Decision Node",
            action="Make decision",
            branches=[
                BranchCondition(expression="x > 0", target_node="positive"),
                BranchCondition(expression="x < 0", target_node="negative"),
            ],
            default_branch="zero",
        )

        assert branch_node.evaluate_condition({"x": 5}) == "positive"
        assert branch_node.evaluate_condition({"x": -3}) == "negative"
        assert branch_node.evaluate_condition({"x": 0}) == "zero"

    def test_branch_node_no_match(self) -> None:
        """Test branch node when no condition matches."""
        branch_node = BranchNode(
            id="decision",
            name="Decision Node",
            action="Make decision",
            branches=[
                BranchCondition(expression="x > 0", target_node="positive"),
            ],
            default_branch=None,
        )

        assert branch_node.evaluate_condition({"x": 0}) is None

    def test_node_factory_branch(self) -> None:
        """Test node factory creates branch nodes correctly."""
        node_def = {
            "type": "branch",
            "id": "branch1",
            "name": "Branch 1",
            "action": "Choose path",
            "branches": [
                {"expression": "True", "target_node": "next1"},
            ],
        }

        node = NodeFactory.from_dict(node_def)
        assert isinstance(node, BranchNode)
        assert node.id == "branch1"
        assert len(node.branches) == 1

    def test_node_factory_loop(self) -> None:
        """Test node factory creates loop nodes correctly."""
        node_def = {
            "type": "loop",
            "id": "loop1",
            "name": "Loop 1",
            "action": "Repeat task",
            "loop_type": "for",
            "variable": "i",
            "max_iterations": 10,
        }

        node = NodeFactory.from_dict(node_def)
        assert isinstance(node, LoopNode)
        assert node.id == "loop1"
        assert node.loop_type == "for"
        assert node.max_iterations == 10

    def test_build_dag(self) -> None:
        """Test DAG building from node definitions."""
        nodes = [
            {
                "id": "start",
                "name": "Start",
                "action": "Begin",
            },
            {
                "type": "branch",
                "id": "decision",
                "name": "Decision",
                "action": "Decide",
                "branches": [],
            },
            {
                "id": "end",
                "name": "End",
                "action": "Finish",
                "depends_on": ["decision"],
            },
        ]

        dag = NodeFactory.build_dag(nodes)

        assert "start" in dag
        assert "decision" in dag
        assert "end" in dag
        assert isinstance(dag["decision"], BranchNode)
        assert dag["end"].depends_on == ["decision"]


class TestWorkflowState:
    """Test workflow state management."""

    def test_get_next_nodes_all_dependencies_met(self) -> None:
        """Test getting next nodes when all dependencies are met."""
        state = WorkflowState(
            workflow_id="test",
            name="Test",
            nodes={
                "a": NodeState(
                    node_id="a",
                    name="A",
                    action="Task A",
                    status=NodeStatus.COMPLETED,
                ),
                "b": NodeState(
                    node_id="b",
                    name="B",
                    action="Task B",
                    depends_on=["a"],
                    status=NodeStatus.PENDING,
                ),
            },
        )

        next_nodes = state.get_next_nodes()
        assert len(next_nodes) == 1
        assert next_nodes[0].node_id == "b"

    def test_get_next_nodes_pending_dependencies(self) -> None:
        """Test getting next nodes when some dependencies are not met.

        Node 'a' has no dependencies, so it should be returned.
        Node 'b' depends on 'a' which is PENDING, so it should NOT be returned.
        """
        state = WorkflowState(
            workflow_id="test",
            name="Test",
            nodes={
                "a": NodeState(
                    node_id="a",
                    name="A",
                    action="Task A",
                    status=NodeStatus.PENDING,
                ),
                "b": NodeState(
                    node_id="b",
                    name="B",
                    action="Task B",
                    depends_on=["a"],
                    status=NodeStatus.PENDING,
                ),
            },
        )

        next_nodes = state.get_next_nodes()
        # Node 'a' has no dependencies, so it's ready
        # Node 'b' depends on 'a' which is PENDING, so it's NOT ready
        assert len(next_nodes) == 1
        assert next_nodes[0].node_id == "a"

    def test_is_complete_all_completed(self) -> None:
        """Test workflow completion when all nodes are completed."""
        state = WorkflowState(
            workflow_id="test",
            name="Test",
            status=WorkflowStatus.RUNNING,
            nodes={
                "a": NodeState(
                    node_id="a",
                    name="A",
                    action="Task A",
                    status=NodeStatus.COMPLETED,
                ),
            },
        )

        assert state.is_complete() is True

    def test_is_complete_still_running(self) -> None:
        """Test workflow not complete when nodes are still pending."""
        state = WorkflowState(
            workflow_id="test",
            name="Test",
            status=WorkflowStatus.RUNNING,
            nodes={
                "a": NodeState(
                    node_id="a",
                    name="A",
                    action="Task A",
                    status=NodeStatus.COMPLETED,
                ),
                "b": NodeState(
                    node_id="b",
                    name="B",
                    action="Task B",
                    status=NodeStatus.PENDING,
                ),
            },
        )

        assert state.is_complete() is False


class TestVisualization:
    """Test workflow visualization."""

    def test_mermaid_generation(self) -> None:
        """Test Mermaid flowchart generation."""
        from clawharness.utils.visualizer import (
            NodeInfo,
            NodeStatus,
            WorkflowSnapshot,
            WorkflowVisualizer,
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            visualizer = WorkflowVisualizer(output_dir=tmp_dir)

            snapshot = WorkflowSnapshot(
                workflow_id="test-viz",
                name="Test Visualization",
                nodes={
                    "start": NodeInfo(name="Start", status=NodeStatus.COMPLETED),
                    "process": NodeInfo(name="Process", status=NodeStatus.RUNNING),
                    "end": NodeInfo(name="End", status=NodeStatus.PENDING),
                },
                edges=[("start", "process"), ("process", "end")],
            )

            mermaid = visualizer.generate_mermaid(snapshot)

            assert "flowchart TD" in mermaid
            assert "start" in mermaid
            assert "process" in mermaid
            assert "end" in mermaid
            assert "-->" in mermaid
