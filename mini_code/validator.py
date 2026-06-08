"""Configuration validation for Mini Code."""

from __future__ import annotations

VALID_PROTOCOLS = {"anthropic", "openai", "openai-compat"}

VALID_PERMISSION_MODES = {
    "default",
    "acceptEdits",
    "plan",
    "bypassPermissions",
    "custom",
    "dontAsk",
}

VALID_TEAMMATE_MODES = {"", "in-process"}

DEFAULT_CONTEXT_WINDOW = 200_000

MODEL_CONTEXT_WINDOWS: list[tuple[str, int]] = [
    ("1m", 1_000_000),
    ("gpt-4.1", 1_000_000),
    ("gpt-4o", 128_000),
    ("gpt-4-turbo", 128_000),
    ("o1", 200_000),
    ("o3", 200_000),
    ("o4", 200_000),
    ("gpt-3.5", 16_385),
    ("claude", 200_000),
]


class ConfigError(Exception):
    """Raised when Mini Code configuration is invalid."""


def lookup_model_context_window(model: str) -> int:
    model_lower = model.lower()
    for fragment, window in MODEL_CONTEXT_WINDOWS:
        if fragment in model_lower:
            return window
    return 0


def validate_providers(raw_providers: list) -> list[dict]:
    if not isinstance(raw_providers, list) or len(raw_providers) == 0:
        raise ConfigError("At least one provider must be configured")

    providers: list[dict] = []
    for index, entry in enumerate(raw_providers):
        label = f"Provider #{index + 1}"
        if not isinstance(entry, dict):
            raise ConfigError(f"{label}: must be a mapping")

        missing = [
            field
            for field in ("name", "protocol", "base_url", "model")
            if field not in entry
        ]
        if missing:
            raise ConfigError(f"{label}: missing fields: {', '.join(missing)}")

        protocol = entry["protocol"]
        if protocol not in VALID_PROTOCOLS:
            raise ConfigError(
                f"{label}: invalid protocol '{protocol}', "
                f"must be one of: {', '.join(sorted(VALID_PROTOCOLS))}"
            )

        context_window = entry.get("context_window", 0)
        if (
            not isinstance(context_window, int)
            or isinstance(context_window, bool)
            or context_window < 0
        ):
            raise ConfigError(f"{label}: context_window must be a positive integer")

        thinking = entry.get("thinking", False)
        if not isinstance(thinking, bool):
            raise ConfigError(f"{label}: thinking must be a boolean")

        max_output_tokens = entry.get("max_output_tokens", 0)
        if (
            not isinstance(max_output_tokens, int)
            or isinstance(max_output_tokens, bool)
            or max_output_tokens < 0
        ):
            raise ConfigError(
                f"{label}: max_output_tokens must be a non-negative integer"
            )

        providers.append(
            {
                "name": entry["name"],
                "protocol": protocol,
                "base_url": entry["base_url"],
                "model": entry["model"],
                "api_key": entry.get("api_key", ""),
                "thinking": thinking,
                "context_window": context_window,
                "max_output_tokens": max_output_tokens,
            }
        )

    return providers


def validate_permission_mode(mode: str) -> str:
    if mode not in VALID_PERMISSION_MODES:
        raise ConfigError(
            f"Invalid permission_mode '{mode}', "
            f"must be one of: {', '.join(sorted(VALID_PERMISSION_MODES))}"
        )
    return mode


def validate_mcp_servers(raw_mcp: list | None) -> list[dict]:
    if raw_mcp is None:
        return []
    if isinstance(raw_mcp, dict):
        raw_mcp = [
            {"name": name, **(entry or {})}
            for name, entry in raw_mcp.items()
            if isinstance(entry, dict)
        ]
    if not isinstance(raw_mcp, list):
        raise ConfigError("'mcp_servers' must be a list of server configs")

    servers: list[dict] = []
    for index, entry in enumerate(raw_mcp):
        label = f"MCP server #{index + 1}"
        if not isinstance(entry, dict):
            raise ConfigError(f"{label}: must be a mapping")

        name = entry.get("name")
        if not name:
            raise ConfigError(f"{label}: missing 'name'")

        has_command = "command" in entry
        has_url = "url" in entry
        if has_command and has_url:
            raise ConfigError(
                f"MCP server '{name}': cannot have both 'command' and 'url'"
            )
        if not has_command and not has_url:
            raise ConfigError(
                f"MCP server '{name}': must have either 'command' or 'url'"
            )

        args = entry.get("args", [])
        headers = entry.get("headers", {})
        env = entry.get("env", {})
        if not isinstance(args, list):
            raise ConfigError(f"MCP server '{name}': args must be a list")
        if not isinstance(headers, dict):
            raise ConfigError(f"MCP server '{name}': headers must be a mapping")
        if not isinstance(env, dict):
            raise ConfigError(f"MCP server '{name}': env must be a mapping")

        servers.append(
            {
                "name": name,
                "command": entry.get("command"),
                "args": args,
                "url": entry.get("url"),
                "headers": headers,
                "env": env,
            }
        )

    return servers


def validate_hooks(raw_hooks: list | None) -> list:
    if raw_hooks is None:
        return []
    if not isinstance(raw_hooks, list):
        raise ConfigError("'hooks' must be a list of hook definitions")
    return raw_hooks


def validate_bool_field(value: object, field_name: str) -> bool:
    if not isinstance(value, bool):
        raise ConfigError(f"'{field_name}' must be a boolean")
    return value


def validate_worktree(raw_worktree: dict | None) -> dict:
    defaults = {
        "symlink_directories": ["node_modules", ".venv", "vendor"],
        "stale_cleanup_interval": 3600,
        "stale_cutoff_hours": 24,
    }

    if raw_worktree is None:
        return defaults
    if not isinstance(raw_worktree, dict):
        raise ConfigError("'worktree' must be a mapping")

    symlink_directories = raw_worktree.get(
        "symlink_directories", defaults["symlink_directories"]
    )
    if not isinstance(symlink_directories, list) or not all(
        isinstance(item, str) for item in symlink_directories
    ):
        raise ConfigError("'worktree.symlink_directories' must be a list of strings")

    stale_cleanup_interval = raw_worktree.get(
        "stale_cleanup_interval", defaults["stale_cleanup_interval"]
    )
    if not isinstance(stale_cleanup_interval, int) or stale_cleanup_interval <= 0:
        raise ConfigError("'worktree.stale_cleanup_interval' must be a positive integer")

    stale_cutoff_hours = raw_worktree.get(
        "stale_cutoff_hours", defaults["stale_cutoff_hours"]
    )
    if not isinstance(stale_cutoff_hours, int) or stale_cutoff_hours <= 0:
        raise ConfigError("'worktree.stale_cutoff_hours' must be a positive integer")

    return {
        "symlink_directories": symlink_directories,
        "stale_cleanup_interval": stale_cleanup_interval,
        "stale_cutoff_hours": stale_cutoff_hours,
    }


def validate_teammate_mode(mode: object) -> str:
    if not isinstance(mode, str) or mode not in VALID_TEAMMATE_MODES:
        raise ConfigError(
            f"Invalid teammate_mode '{mode}', "
            f"must be one of: {', '.join(repr(m) for m in sorted(VALID_TEAMMATE_MODES))}"
        )
    return mode


def validate_config_structure(raw: object) -> dict:
    if not isinstance(raw, dict) or "providers" not in raw:
        raise ConfigError("Config must contain a 'providers' list")

    return {
        "providers": validate_providers(raw["providers"]),
        "permission_mode": validate_permission_mode(
            raw.get("permission_mode", "default")
        ),
        "mcp_servers": validate_mcp_servers(raw.get("mcp_servers")),
        "hooks": validate_hooks(raw.get("hooks")),
        "enable_fork": validate_bool_field(
            raw.get("enable_fork", False), "enable_fork"
        ),
        "enable_verification_agent": validate_bool_field(
            raw.get("enable_verification_agent", False),
            "enable_verification_agent",
        ),
        "worktree": validate_worktree(raw.get("worktree")),
        "teammate_mode": validate_teammate_mode(raw.get("teammate_mode", "")),
        "enable_coordinator_mode": validate_bool_field(
            raw.get("enable_coordinator_mode", False),
            "enable_coordinator_mode",
        ),
    }
