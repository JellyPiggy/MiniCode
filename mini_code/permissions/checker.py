from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Any

from mini_code.permissions.dangerous import DangerousCommandDetector, is_safe_command
from mini_code.permissions.modes import DecisionEffect, PermissionMode, mode_decide
from mini_code.permissions.rules import RuleEngine, extract_content
from mini_code.permissions.sandbox import PathSandbox
from mini_code.tools.base import Tool

_PLAN_MODE_ALLOWED_TOOLS = frozenset(
    {"Agent", "ToolSearch", "AskUserQuestion", "ExitPlanMode"}
)


@dataclass
class Decision:
    effect: DecisionEffect
    reason: str


class PermissionChecker:
    def __init__(
        self,
        detector: DangerousCommandDetector,
        sandbox: PathSandbox,
        rule_engine: RuleEngine,
        mode: PermissionMode = PermissionMode.DEFAULT,
    ) -> None:
        self.detector = detector
        self.sandbox = sandbox
        self.rule_engine = rule_engine
        self.mode = mode
        self.plan_file_path = ""

    def check(self, tool: Tool, arguments: dict[str, Any]) -> Decision:
        content = extract_content(tool.name, arguments)

        if self.mode == PermissionMode.PLAN:
            if tool.name in _PLAN_MODE_ALLOWED_TOOLS:
                return Decision(effect="allow", reason="Plan mode allowed tool")
            if tool.name in ("WriteFile", "EditFile") and content:
                if self._is_plan_file(content):
                    return Decision(effect="allow", reason="Plan mode plan file write")

        if tool.category == "command" and is_safe_command(content or ""):
            return Decision(effect="allow", reason="Safe read-only command")

        if tool.category == "command":
            hit, reason = self.detector.detect(content)
            if hit:
                return Decision(effect="deny", reason=f"Dangerous command blocked: {reason}")

        if tool.category in ("read", "write") and content:
            ok, reason = self.sandbox.check(content)
            if not ok:
                return Decision(effect="deny", reason=f"Path sandbox blocked: {reason}")

        rule_result = self.rule_engine.evaluate(tool.name, content)
        if rule_result == "allow":
            return Decision(effect="allow", reason="Permission rule allowed")
        if rule_result == "deny":
            return Decision(effect="deny", reason="Permission rule denied")

        effect = mode_decide(self.mode, tool.category)
        if effect == "allow":
            return Decision(effect="allow", reason=f"Permission mode {self.mode.value} allowed")
        if effect == "deny":
            return Decision(effect="deny", reason=f"Permission mode {self.mode.value} denied")

        return Decision(effect="ask", reason="User confirmation required")

    def _is_plan_file(self, target_path: str) -> bool:
        if not self.plan_file_path or not target_path:
            return ".mini_code/plans/" in target_path
        try:
            absolute_target = os.path.abspath(target_path)
            absolute_plan = os.path.abspath(self.plan_file_path)
            if absolute_target == absolute_plan:
                return True
        except Exception:
            pass
        if os.path.basename(target_path) == os.path.basename(self.plan_file_path):
            return True
        return ".mini_code/plans/" in target_path
