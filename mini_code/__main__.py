from __future__ import annotations

import argparse
import asyncio
import logging
import os
import sys
from pathlib import Path

from mini_code.config import ConfigError, load_config
from mini_code.permissions import PermissionMode

def main() -> None:
    Path(".mini_code").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(name)s %(message)s",
        filename=".mini_code/debug.log",
        filemode="w",
    )

    parser = argparse.ArgumentParser(
        prog="mini-code",
        description="Mini Code terminal coding assistant",
    )
    parser.add_argument(
        "--mode",
        choices=[mode.value for mode in PermissionMode],
        default=None,
        help="Permission mode, overriding config.yaml",
    )
    parser.add_argument(
        "-p",
        metavar="PROMPT",
        default=None,
        help="Run non-interactively with a prompt",
    )
    args = parser.parse_args()

    if args.p is not None:
        try:
            config = load_config()
        except ConfigError as exc:
            print(f"Error: {exc}", file=sys.stderr)
            sys.exit(1)
        mode = PermissionMode(args.mode or config.permission_mode)
        asyncio.run(_run_prompt(config, mode, args.p))
        return

    try:
        config = load_config()
    except ConfigError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    mode = PermissionMode(args.mode or config.permission_mode)
    try:
        from mini_code.app import MiniCodeApp
    except RuntimeError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)

    app = MiniCodeApp(
        providers=config.providers,
        permission_mode=mode,
        mcp_servers=config.mcp_servers,
        worktree_config=config.worktree,
        raw_hooks=config.raw_hooks,
    )
    app.run()


async def _run_prompt(config, permission_mode: PermissionMode, prompt: str) -> None:
    from mini_code.agent import Agent
    from mini_code.agents import AgentLoader
    from mini_code.client import create_client, resolve_context_window
    from mini_code.conversation import ConversationManager
    from mini_code.hooks import HookEngine, load_hooks
    from mini_code.instructions import load_instructions
    from mini_code.permissions import (
        DangerousCommandDetector,
        PathSandbox,
        PermissionChecker,
        RuleEngine,
    )
    from mini_code.skills import SkillLoader
    from mini_code.tasks import TaskManager
    from mini_code.teams import TeamManager
    from mini_code.tools import create_default_registry
    from mini_code.trace import TraceManager
    from mini_code.mcp import MCPManager

    provider = config.providers[0]
    await resolve_context_window(provider)
    client = create_client(provider)
    work_dir = os.getcwd()
    home = Path.home()

    checker = PermissionChecker(
        detector=DangerousCommandDetector(),
        sandbox=PathSandbox(work_dir),
        rule_engine=RuleEngine(
            user_rules_path=home / ".mini_code" / "permissions.yaml",
            project_rules_path=Path(work_dir) / ".mini_code" / "permissions.yaml",
            local_rules_path=Path(work_dir) / ".mini_code" / "permissions.local.yaml",
        ),
        mode=permission_mode,
    )

    skill_loader = SkillLoader(work_dir)
    agent_loader = AgentLoader(work_dir)
    trace_manager = TraceManager(work_dir)
    task_manager = TaskManager(trace_manager)
    team_manager = TeamManager()
    registry = create_default_registry(
        agent_loader=agent_loader,
        task_manager=task_manager,
        team_manager=team_manager,
        work_dir=work_dir,
    )
    mcp_manager = MCPManager()
    hook_engine = HookEngine(load_hooks(config.raw_hooks))
    mcp_manager.load_configs(config.mcp_servers)
    for error in await mcp_manager.register_all_tools(registry):
        print(f"Warning: {error}", file=sys.stderr)

    try:
        agent = Agent(
            client=client,
            registry=registry,
            protocol=provider.protocol,
            work_dir=work_dir,
            permission_checker=checker,
            context_window=provider.get_context_window(),
            instructions_content=load_instructions(work_dir),
            hook_engine=hook_engine,
        )
        agent.set_skill_catalog(skill_loader.catalog_text())
        agent.set_agent_catalog(agent_loader.catalog_text())
        result = await agent.run_to_completion(prompt, ConversationManager())
        print(result, flush=True)
    finally:
        await mcp_manager.shutdown()


if __name__ == "__main__":
    main()
