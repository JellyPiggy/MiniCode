# Mini Code

[English](README.md)

Mini Code 是一个 Python 终端 AI 编程助手。它可以在交互式 Textual 界面中运行，也可以通过非交互式 prompt 模式执行一次性任务；它支持本地代码工具、LLM Provider、权限控制，并可以通过 MCP、Skills、子代理、Worktree、Teams 和 Hooks 扩展能力。

## 功能特性

- 支持 Anthropic、OpenAI 和 OpenAI-compatible Provider
- 支持流式 Agent 主循环、工具调用和 token 使用统计
- 内置文件读取、写入、编辑、Shell、Glob 和 Grep 工具
- 支持权限模式、路径沙箱和危险命令检测
- 支持交互式 Textual UI 和 `mini-code -p` 非交互模式
- 支持 `/status`、`/memory`、`/session`、`/skill`、`/mcp`、`/tasks`、`/team`、`/worktree` 等 Slash Commands
- 支持会话持久化、记忆、恢复和上下文压缩
- 支持 MCP 工具发现与调用
- 支持 Skills、子代理、任务 Trace、Git Worktree、团队邮箱和 Hooks

## 环境要求

- Python 3.11+
- 至少配置一个可用 Provider 的 API Key

## 安装

在项目根目录执行：

```bash
python -m pip install -e .
```

开发环境可以安装开发依赖：

```bash
python -m pip install -e ".[dev]"
```

如果你的安装器不支持 dependency groups，可以单独安装测试依赖：

```bash
python -m pip install pytest pytest-asyncio
```

## 配置

在你的项目中创建 `.mini_code/config.yaml`：

```yaml
providers:
  - name: main
    protocol: anthropic
    base_url: https://api.anthropic.com
    model: claude-sonnet-4-6
    api_key: ${ANTHROPIC_API_KEY}

permission_mode: default
```

OpenAI-compatible 示例：

```yaml
providers:
  - name: main
    protocol: openai-compat
    base_url: https://api.openai.com/v1
    model: gpt-4.1
    api_key: ${OPENAI_API_KEY}
```

## 快速上手

启动交互式界面：

```bash
mini-code
```

执行一次性任务：

```bash
mini-code -p "总结这个仓库"
```

临时覆盖权限模式：

```bash
mini-code --mode acceptEdits
```

## 常用命令

在交互式界面中可以使用：

```text
/help
/status
/permission plan
/memory show
/session list
/skill list
/agents
/tasks
/trace
/mcp
/worktree list
/team list
```

## 运行测试

```bash
python -m pytest tests
```

## 项目说明

Mini Code 会把本地运行状态存储在 `.mini_code/` 目录下。该目录已被 git 忽略，里面可能包含会话历史、本地配置、trace 等机器相关数据。
