# ClawHarness - AI Task Execution Framework

Enterprise-grade AI task execution framework with tri-system architecture.

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│              OpenClaw Skill Layer (Control)              │
│  start_workflow | pause | resume | get_status | result   │
└─────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│           LangGraph Workflow Layer (Orchestration)       │
│     DAG Split | Node Dispatch | Multi-branch | Loop      │
└─────────────────────────────────────────────────────────┘
                            │
                            ▼
┌─────────────────────────────────────────────────────────┐
│          Claude Code Executor Layer (Execution)          │
│         claude --print --permission-mode bypass         │
└─────────────────────────────────────────────────────────┘
```

## Installation

```bash
pip install -r requirements.txt
```

## Quick Start

```python
from clawharness.openclaw_skill import start_workflow

workflow_def = {
    "name": "demo",
    "nodes": [
        {"id": "step1", "action": "Write hello world app"},
        {"id": "step2", "action": "Test the app", "depends_on": ["step1"]},
    ]
}
result = start_workflow(workflow_def, {"input": "test"})
```

## Features

- **State Persistence**: JSON checkpoints after each step
- **Breakpoint Resume**: Skip completed steps
- **Exception Retry**: Exponential backoff
- **Flow Visualization**: Mermaid flowcharts with real-time status

## License

MIT
