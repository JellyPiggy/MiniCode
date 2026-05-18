from __future__ import annotations

from mini_code.prompts import (
    PromptBuilder,
    PromptSection,
    build_environment_context,
    build_plan_mode_reminder,
    build_system_prompt,
)


def test_prompt_builder_orders_sections_by_priority() -> None:
    prompt = (
        PromptBuilder()
        .add(PromptSection("second", 20, "second"))
        .add(PromptSection("first", 10, "first"))
        .build()
    )

    assert prompt == "first\n\nsecond"


def test_build_system_prompt_contains_mini_code_identity_and_context() -> None:
    prompt = build_system_prompt(
        custom_instructions="Use snake_case.",
        skill_section="# Skills\nA",
        memory_section="# Memory\nB",
        work_dir="/repo",
    )

    assert "You are Mini Code" in prompt
    assert "Working directory: /repo" in prompt
    assert "Use snake_case." in prompt
    assert "# Skills" in prompt
    assert "# Memory" in prompt


def test_build_system_prompt_appends_hook_prompts() -> None:
    prompt = build_system_prompt(hook_prompts=["hook note"])

    assert "# Hook Injected Context" in prompt
    assert "hook note" in prompt


def test_build_system_prompt_coordinator_mode() -> None:
    prompt = build_system_prompt(
        coordinator_mode=True,
        agent_catalog=[("reviewer", "Review code")],
    )

    assert "Mini Code coordinator" in prompt
    assert "reviewer" in prompt


def test_build_environment_context_includes_catalogs_and_active_skills() -> None:
    context = build_environment_context(
        "/repo",
        active_skills={"test": "run tests"},
        skill_catalog="skill catalog",
        agent_catalog="agent catalog",
    )

    assert "Current working directory: /repo" in context
    assert "agent catalog" in context
    assert "skill catalog" in context
    assert "### Skill: test" in context
    assert "run tests" in context


def test_build_plan_mode_reminder_variants() -> None:
    first = build_plan_mode_reminder("PLAN.md", plan_exists=False, iteration=1)
    sparse = build_plan_mode_reminder("PLAN.md", plan_exists=True, iteration=6)

    assert "Plan mode is active" in first
    assert "No plan file exists yet" in first
    assert "Plan mode still active" in sparse
