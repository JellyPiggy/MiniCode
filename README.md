# Mini Code

[中文文档](README.zh-CN.md)

Mini Code is a Python terminal coding assistant. It can run in an interactive Textual UI or in a non-interactive prompt mode, use local coding tools, call LLM providers, manage permissions, and extend itself with MCP servers, skills, subagents, worktrees, teams, and hooks.

## Features

- Anthropic, OpenAI, and OpenAI-compatible provider support
- Streaming agent loop with tool calls and usage tracking
- File read/write/edit tools, shell execution, glob, and grep
- Permission modes, path sandboxing, and dangerous command checks
- Interactive Textual UI and `mini-code -p` prompt mode
- Slash commands for status, memory, sessions, skills, MCP, tasks, teams, and worktrees
- Session persistence, memory, recovery, and context compaction
- MCP tool discovery and execution
- Skills, subagents, task trace, git worktrees, team mailboxes, and hooks

## Requirements

- Python 3.11+
- An API key for at least one configured provider

## Installation

From the project root:

```bash
python -m pip install -e .
```

For development:

```bash
python -m pip install -e ".[dev]"
```

If your installer does not support dependency groups, install pytest separately:

```bash
python -m pip install pytest pytest-asyncio
```

## Configuration

Create `.mini_code/config.yaml` in your project:

```yaml
providers:
  - name: main
    protocol: anthropic
    base_url: https://api.anthropic.com
    model: claude-sonnet-4-6
    api_key: ${ANTHROPIC_API_KEY}

permission_mode: default
```

OpenAI-compatible example:

```yaml
providers:
  - name: main
    protocol: openai-compat
    base_url: https://api.openai.com/v1
    model: gpt-4.1
    api_key: ${OPENAI_API_KEY}
```

## Quick Start

Run the interactive UI:

```bash
mini-code
```

Run a one-shot prompt:

```bash
mini-code -p "Summarize this repository"
```

Override permission mode for a run:

```bash
mini-code --mode acceptEdits
```

## Useful Commands

Inside the interactive UI:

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

## Testing

```bash
python -m pytest tests
```

## Project Notes

Mini Code stores local runtime state under `.mini_code/`. That directory is ignored by git and may contain session history, local config, traces, and other machine-specific data.
