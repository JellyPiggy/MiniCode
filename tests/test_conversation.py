from __future__ import annotations

from mini_code.conversation import ConversationManager, Message, estimate_tokens


def test_current_tokens_without_anchor_uses_estimate() -> None:
    conv = ConversationManager()
    conv.add_user_message("x" * 350)

    assert conv.current_tokens() == estimate_tokens(conv.history) == 100


def test_current_tokens_uses_usage_anchor_plus_tail_estimate() -> None:
    conv = ConversationManager()
    conv.add_user_message("hello")
    conv.record_usage_anchor(input_tokens=8000, output_tokens=100)
    baseline = conv.current_tokens()

    conv.add_user_message("x" * 700)

    assert baseline == 8100
    assert conv.current_tokens() == baseline + 200


def test_usage_anchor_includes_cache_tokens() -> None:
    conv = ConversationManager()
    conv.add_user_message("hello")
    conv.record_usage_anchor(
        input_tokens=8000,
        output_tokens=100,
        cache_read=1000,
        cache_creation=150,
    )

    assert conv.current_tokens() == 9250


def test_replace_history_resets_injected_flags_and_anchor() -> None:
    conv = ConversationManager()
    conv.inject_environment("env")
    conv.record_usage_anchor(input_tokens=100)

    conv.replace_history([Message(role="user", content="new")])

    assert conv.env_injected is False
    assert conv.ltm_injected is False
    assert conv.baseline_tokens == 0
    assert conv.current_tokens() == estimate_tokens(conv.history)


def test_inject_long_term_memory_inserts_after_environment_once() -> None:
    conv = ConversationManager()
    conv.inject_environment("env")
    conv.inject_long_term_memory("project rules", "user prefs")
    conv.inject_long_term_memory("other", "ignored")

    assert conv.history[0].content == "env"
    assert "miniCodeMd" in conv.history[1].content
    assert "project rules" in conv.history[1].content
    assert "autoMemory" in conv.history[1].content
    assert len(conv.history) == 2


def test_inject_long_term_memory_skips_empty_input() -> None:
    conv = ConversationManager()
    conv.inject_long_term_memory("", "")

    assert conv.history == []
