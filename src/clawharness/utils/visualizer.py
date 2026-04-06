"""Workflow visualization utilities for generating Mermaid flowcharts."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .logger import get_logger

if TYPE_CHECKING:
    pass

logger = get_logger(__name__)


class NodeStatus(str, Enum):
    """Status of a workflow node."""

    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


@dataclass
class NodeInfo:
    """Information about a workflow node.

    Attributes:
        name: Node name
        status: Current execution status
        started_at: When execution started
        completed_at: When execution completed
        error: Error message if failed
        result: Execution result if completed
        retry_count: Number of retries attempted
    """

    name: str
    status: NodeStatus = NodeStatus.PENDING
    started_at: datetime | None = None
    completed_at: datetime | None = None
    error: str | None = None
    result: Any = None
    retry_count: int = 0


@dataclass
class WorkflowSnapshot:
    """Snapshot of workflow state for visualization.

    Attributes:
        workflow_id: Unique workflow identifier
        name: Workflow name
        nodes: Dictionary of node name to NodeInfo
        edges: List of (from_node, to_node) tuples representing flow
        current_node: Name of currently executing node
        started_at: When workflow started
        completed_at: When workflow completed
        metadata: Additional workflow metadata
    """

    workflow_id: str
    name: str
    nodes: dict[str, NodeInfo] = field(default_factory=dict)
    edges: list[tuple[str, str]] = field(default_factory=list)
    current_node: str | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        """Convert snapshot to dictionary."""
        return {
            "workflow_id": self.workflow_id,
            "name": self.name,
            "nodes": {
                name: {
                    "status": node.status.value,
                    "started_at": (
                        node.started_at.isoformat() if node.started_at else None
                    ),
                    "completed_at": (
                        node.completed_at.isoformat()
                        if node.completed_at
                        else None
                    ),
                    "error": node.error,
                    "result": node.result,
                    "retry_count": node.retry_count,
                }
                for name, node in self.nodes.items()
            },
            "edges": [{"from": f, "to": t} for f, t in self.edges],
            "current_node": self.current_node,
            "started_at": (
                self.started_at.isoformat() if self.started_at else None
            ),
            "completed_at": (
                self.completed_at.isoformat() if self.completed_at else None
            ),
            "metadata": self.metadata,
        }


class WorkflowVisualizer:
    """Generates visualization artifacts for workflow execution.

    This class creates Mermaid flowchart definitions and HTML pages
    for visualizing workflow DAGs with real-time status updates.

    Example:
        visualizer = WorkflowVisualizer(output_dir="./workflow_views")
        visualizer.add_node("start", NodeInfo(name="start", status=NodeStatus.COMPLETED))
        visualizer.add_edge("start", "process")
        html_path = visualizer.generate_html(snapshot)
    """

    STATUS_COLORS: dict[NodeStatus, str] = {
        NodeStatus.PENDING: "#e1e5eb",
        NodeStatus.RUNNING: "#fef3c7",
        NodeStatus.COMPLETED: "#d1fae5",
        NodeStatus.FAILED: "#fee2e2",
        NodeStatus.SKIPPED: "#e5e7eb",
    }

    def __init__(self, output_dir: str | Path = "./workflow_views") -> None:
        """Initialize the visualizer.

        Args:
            output_dir: Directory to write visualization artifacts
        """
        self.output_dir = Path(output_dir)
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self._nodes: dict[str, NodeInfo] = {}
        self._edges: list[tuple[str, str]] = []

    def add_node(self, name: str, info: NodeInfo | None = None) -> None:
        """Add a node to the workflow graph.

        Args:
            name: Node name
            info: Optional node information
        """
        if info is None:
            info = NodeInfo(name=name)
        self._nodes[name] = info

    def add_edge(self, from_node: str, to_node: str) -> None:
        """Add a directed edge between nodes.

        Args:
            from_node: Source node name
            to_node: Target node name
        """
        self._edges.append((from_node, to_node))

    def generate_mermaid(self, snapshot: WorkflowSnapshot) -> str:
        """Generate Mermaid flowchart definition.

        Args:
            snapshot: Current workflow state snapshot

        Returns:
            Mermaid flowchart definition string
        """
        lines = ["flowchart TD"]

        for name, node in snapshot.nodes.items():
            status = node.status
            color = self.STATUS_COLORS.get(status, "#e1e5eb")

            label = name
            if status == NodeStatus.RUNNING:
                label = f"{name} 👟"
            elif status == NodeStatus.FAILED:
                label = f"{name} ❌"
            elif status == NodeStatus.COMPLETED:
                label = f"{name} ✅"

            lines.append(
                f'    {self._escape_id(name)}["{label}"]:::{"status-" + status.value}'
            )

        lines.append("")
        lines.append("    classDef status-pending fill:#e1e5eb,stroke:#9ca3af")
        lines.append("    classDef status-running fill:#fef3c7,stroke:#f59e0b")
        lines.append("    classDef status-completed fill:#d1fae5,stroke:#10b981")
        lines.append("    classDef status-failed fill:#fee2e2,stroke:#ef4444")
        lines.append("    classDef status-skipped fill:#e5e7eb,stroke:#6b7280")

        for from_node, to_node in snapshot.edges:
            lines.append(
                f"    {self._escape_id(from_node)} --> {self._escape_id(to_node)}"
            )

        return "\n".join(lines)

    def generate_html(
        self,
        snapshot: WorkflowSnapshot,
        output_path: Path | None = None,
    ) -> Path:
        """Generate an HTML page visualizing the workflow.

        Args:
            snapshot: Current workflow state snapshot
            output_path: Optional output path; defaults to {workflow_id}.html

        Returns:
            Path to generated HTML file
        """
        if output_path is None:
            output_path = self.output_dir / f"{snapshot.workflow_id}.html"

        mermaid_def = self.generate_mermaid(snapshot)
        snapshot_json = json.dumps(snapshot.to_dict(), indent=2)

        html_content = f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Workflow: {snapshot.name}</title>
    <script src="https://cdn.jsdelivr.net/npm/mermaid/dist/mermaid.min.js"></script>
    <style>
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            max-width: 1200px;
            margin: 0 auto;
            padding: 20px;
            background: #f9fafb;
        }}
        h1 {{ color: #111827; }}
        .container {{
            background: white;
            border-radius: 8px;
            box-shadow: 0 1px 3px rgba(0,0,0,0.1);
            padding: 20px;
            margin-bottom: 20px;
        }}
        .metadata {{
            display: grid;
            grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
            gap: 16px;
            margin-bottom: 20px;
        }}
        .metadata-item {{
            background: #f3f4f6;
            padding: 12px;
            border-radius: 6px;
        }}
        .metadata-label {{
            font-size: 12px;
            color: #6b7280;
            text-transform: uppercase;
        }}
        .metadata-value {{
            font-size: 14px;
            font-weight: 500;
            color: #111827;
        }}
        .status-legend {{
            display: flex;
            gap: 16px;
            margin-bottom: 20px;
            flex-wrap: wrap;
        }}
        .legend-item {{
            display: flex;
            align-items: center;
            gap: 6px;
            font-size: 13px;
        }}
        .legend-color {{
            width: 16px;
            height: 16px;
            border-radius: 4px;
        }}
        .mermaid {{
            background: white;
        }}
        #snapshot-data {{
            display: none;
        }}
        #node-details {{
            margin-top: 20px;
        }}
        .node-detail {{
            background: white;
            border: 1px solid #e5e7eb;
            border-radius: 6px;
            padding: 16px;
            margin-bottom: 12px;
        }}
        .node-detail h3 {{
            margin: 0 0 12px 0;
            font-size: 16px;
        }}
        .node-detail.status-failed {{
            border-color: #fca5a5;
            background: #fef2f2;
        }}
        pre {{
            background: #1f2937;
            color: #f9fafb;
            padding: 12px;
            border-radius: 6px;
            overflow-x: auto;
            font-size: 12px;
        }}
    </style>
</head>
<body>
    <h1>Workflow: {snapshot.name}</h1>

    <div class="container">
        <div class="metadata">
            <div class="metadata-item">
                <div class="metadata-label">Workflow ID</div>
                <div class="metadata-value">{snapshot.workflow_id}</div>
            </div>
            <div class="metadata-item">
                <div class="metadata-label">Status</div>
                <div class="metadata-value">{snapshot.current_node or 'Idle'}</div>
            </div>
            <div class="metadata-item">
                <div class="metadata-label">Started</div>
                <div class="metadata-value">{snapshot.started_at or 'N/A'}</div>
            </div>
            <div class="metadata-item">
                <div class="metadata-label">Completed</div>
                <div class="metadata-value">{snapshot.completed_at or 'In Progress'}</div>
            </div>
        </div>

        <div class="status-legend">
            <div class="legend-item">
                <div class="legend-color" style="background: #e1e5eb"></div>
                <span>Pending</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: #fef3c7"></div>
                <span>Running</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: #d1fae5"></div>
                <span>Completed</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: #fee2e2"></div>
                <span>Failed</span>
            </div>
            <div class="legend-item">
                <div class="legend-color" style="background: #e5e7eb"></div>
                <span>Skipped</span>
            </div>
        </div>

        <div class="mermaid">
{mermaid_def}
        </div>
    </div>

    <div class="container" id="node-details">
        <h2>Node Details</h2>
        <div id="node-list"></div>
    </div>

    <div id="snapshot-data">{snapshot_json}</div>

    <script>
        mermaid.initialize({{ startOnLoad: true }});

        const snapshot = JSON.parse(document.getElementById('snapshot-data').textContent);
        const nodeList = document.getElementById('node-list');

        Object.entries(snapshot.nodes).forEach(([name, node]) => {{
            const div = document.createElement('div');
            div.className = 'node-detail status-' + node.status;
            div.innerHTML = `
                <h3>${{name}} <small>(${{node.status}})</small></h3>
                <p><strong>Started:</strong> ${{node.started_at || 'N/A'}}</p>
                <p><strong>Completed:</strong> ${{node.completed_at || 'N/A'}}</p>
                ${{node.error ? '<p><strong>Error:</strong></p><pre>' + node.error + '</pre>' : ''}}
                ${{node.result ? '<p><strong>Result:</strong></p><pre>' + JSON.stringify(node.result, null, 2) + '</pre>' : ''}}
                <p><strong>Retries:</strong> ${{node.retry_count}}</p>
            `;
            nodeList.appendChild(div);
        }});
    </script>
</body>
</html>"""

        output_path.write_text(html_content, encoding="utf-8")
        logger.info("html_generated", path=str(output_path))
        return output_path

    @staticmethod
    def _escape_id(name: str) -> str:
        """Escape a node name for use in Mermaid IDs."""
        return name.replace(" ", "_").replace("-", "_").replace(".", "_")

    def to_mermaid_file(self, snapshot: WorkflowSnapshot, path: Path | None = None) -> Path:
        """Write Mermaid definition to a file.

        Args:
            snapshot: Current workflow state snapshot
            path: Optional output path

        Returns:
            Path to generated file
        """
        if path is None:
            path = self.output_dir / f"{snapshot.workflow_id}.mmd"

        path.write_text(self.generate_mermaid(snapshot), encoding="utf-8")
        return path


__all__ = ["WorkflowVisualizer", "NodeStatus", "NodeInfo", "WorkflowSnapshot"]
