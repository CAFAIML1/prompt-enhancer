"""Tests for prompt template construction and response cleanup."""

from prompt_enhancer.prompts import PROMPT_MODES, build_system_prompt, strip_fences


def test_build_system_prompt_auto():
    prompt = build_system_prompt("auto")
    assert "Reply in Ukrainian." in prompt
    assert "Reply in Russian." in prompt


def test_build_system_prompt_all_modes():
    assert set(PROMPT_MODES.keys()) == {"auto", "coding", "translate", "concise"}
    assert "Acceptance criteria" in build_system_prompt("auto", mode="coding")
    assert "technical translator" in build_system_prompt("auto", mode="translate")
    assert "minimal token usage" in build_system_prompt("auto", mode="concise")
    assert build_system_prompt("auto", mode="unknown") == build_system_prompt("auto", mode="auto")


def test_build_system_prompt_fixed_language():
    prompt = build_system_prompt("Ukrainian")
    assert prompt.endswith('Reply in Ukrainian."')
    assert "Reply in Russian." not in prompt


def test_build_system_prompt_none_or_empty():
    for value in ("", "none"):
        prompt = build_system_prompt(value)
        assert "Reply in " not in prompt


def test_strip_fences_removes_wrapping_code_fence():
    assert strip_fences("```markdown\nHello world\n```") == "Hello world"
    assert strip_fences("```c++\nint x = 1;\n```") == "int x = 1;"
    assert strip_fences("```plain-text\nLine 1\nLine 2\n```") == "Line 1\nLine 2"
    assert strip_fences("```\nLine 1\nLine 2\n```") == "Line 1\nLine 2"


def test_strip_fences_preserves_plain_text():
    text = "Plain prompt with `inline code`."
    assert strip_fences(text) == text
