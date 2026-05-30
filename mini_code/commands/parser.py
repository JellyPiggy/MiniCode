from __future__ import annotations

from mini_code.commands.registry import CommandRegistry


def parse_command(text: str) -> tuple[str, str, bool]:
    text = text.strip()
    if not text.startswith("/"):
        return "", "", False
    text = text[1:]
    if not text:
        return "", "", True
    parts = text.split(None, 1)
    name = parts[0].lower()
    args = parts[1].strip() if len(parts) > 1 else ""
    return name, args, True


def complete(registry: CommandRegistry, prefix: str) -> list[tuple[str, str]]:
    prefix = prefix.lstrip("/")
    seen: set[str] = set()
    matches: list[tuple[str, str]] = []
    for command in registry.list_commands():
        if command.name in seen:
            continue
        if command.name.startswith(prefix) or any(
            alias.startswith(prefix) for alias in command.aliases
        ):
            seen.add(command.name)
            description = command.description
            if len(description) > 30:
                description = description[:28] + "..."
            display = f"/{command.name:<16} - {description}"
            matches.append((display, "/" + command.name))
    matches.sort(key=lambda item: item[1])
    return matches[:8]
