# CLAUDE.md - ClawHarness Project

## 项目概述
ClawHarness 是一个企业级 AI 任务执行框架，采用三层架构：
- **OpenClaw Skill Layer**: 控制层，负责启动、监控、暂停、恢复工作流
- **LangGraph Workflow Layer**: 编排层，负责 DAG 拆分、节点调度
- **Claude Code Executor Layer**: 执行层，负责调用 Claude Code 执行任务

## 技术栈
- Python 3.11+
- LangGraph
- Claude Code CLI
- Pydantic
- PyYAML
- structlog

## 核心功能
- 状态持久化 (Redis/File)
- 断点续传
- 异常重试 (指数退避)
- 流程可视化 (Mermaid)
- 多分支/循环支持

## 工作流程
1. 通过 OpenClaw Skill 启动工作流
2. LangGraph 将任务拆分为 DAG
3. Claude Code Executor 执行每个节点
4. 每步保存检查点
5. 可视化展示执行状态
