"""Demo workflow examples for ClawHarness.

This module demonstrates various workflow patterns:
- Simple sequential workflow
- Multi-branch workflow
- Loop workflow
"""

from clawharness.langgraph_workflow.nodes import (
    BranchCondition,
    BranchNode,
    LoopNode,
    NodeFactory,
    WorkflowNode,
)
from clawharness.langgraph_workflow.workflow import WorkflowManager
from clawharness.openclaw_skill.skill import start_workflow


def create_simple_workflow() -> dict:
    """Create a simple sequential workflow definition.

    Returns:
        Workflow definition dictionary.
    """
    return {
        "name": "Simple Sequential Workflow",
        "nodes": [
            {
                "id": "setup",
                "name": "Setup",
                "action": "Create a new Python file called hello.py with a simple hello world function.",
            },
            {
                "id": "test",
                "name": "Test",
                "action": "Run the hello.py file and capture output.",
                "depends_on": ["setup"],
            },
            {
                "id": "validate",
                "name": "Validate",
                "action": "Verify the output contains 'Hello, World!'",
                "depends_on": ["test"],
            },
        ],
    }


def create_branching_workflow() -> dict:
    """Create a workflow with branching logic.

    Returns:
        Workflow definition dictionary.
    """
    return {
        "name": "Branching Workflow",
        "nodes": [
            {
                "id": "check_env",
                "name": "Check Environment",
                "action": "Check if the system is Windows, Linux, or macOS.",
            },
            {
                "type": "branch",
                "id": "platform_branch",
                "name": "Platform Branch",
                "action": "Branch based on detected platform.",
                "depends_on": ["check_env"],
                "branches": [
                    {
                        "expression": "platform == 'windows'",
                        "target_node": "windows_setup",
                    },
                    {
                        "expression": "platform == 'linux'",
                        "target_node": "linux_setup",
                    },
                ],
                "default_branch": "unknown_platform",
            },
            {
                "id": "windows_setup",
                "name": "Windows Setup",
                "action": "Run Windows-specific setup commands.",
                "depends_on": ["platform_branch"],
            },
            {
                "id": "linux_setup",
                "name": "Linux Setup",
                "action": "Run Linux-specific setup commands.",
                "depends_on": ["platform_branch"],
            },
            {
                "id": "unknown_platform",
                "name": "Unknown Platform",
                "action": "Handle unknown platform gracefully.",
                "depends_on": ["platform_branch"],
            },
            {
                "id": "finish",
                "name": "Finish",
                "action": "Report completion status.",
                "depends_on": ["windows_setup", "linux_setup", "unknown_platform"],
            },
        ],
    }


def create_loop_workflow() -> dict:
    """Create a workflow with loop pattern.

    Returns:
        Workflow definition dictionary.
    """
    return {
        "name": "Loop Workflow",
        "nodes": [
            {
                "id": "init_counter",
                "name": "Initialize Counter",
                "action": "Set counter to 0.",
            },
            {
                "type": "loop",
                "id": "processing_loop",
                "name": "Processing Loop",
                "action": "Process items in batch.",
                "depends_on": ["init_counter"],
                "loop_type": "while",
                "condition": "counter < 5",
                "max_iterations": 5,
            },
            {
                "id": "cleanup",
                "name": "Cleanup",
                "action": "Clean up processed items.",
                "depends_on": ["processing_loop"],
            },
        ],
    }


def run_demo() -> None:
    """Run a demonstration workflow."""
    print("=" * 60)
    print("ClawHarness Demo Workflow")
    print("=" * 60)

    workflow_def = create_simple_workflow()
    print(f"\nStarting workflow: {workflow_def['name']}")
    print(f"Nodes: {[n['id'] for n in workflow_def['nodes']]}")

    result = start_workflow(workflow_def, {"input": "demo"})
    print(f"\nWorkflow started:")
    print(f"  Workflow ID: {result['workflow_id']}")
    print(f"  Status: {result['status']}")


if __name__ == "__main__":
    run_demo()
