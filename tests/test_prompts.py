"""Tests for prompt template construction and response cleanup."""

from prompt_enhancer.prompts import build_system_prompt, strip_fences


def test_build_system_prompt_auto():
    prompt = build_system_prompt("auto")
    assert "Reply in Ukrainian." in prompt
    assert "Reply in Russian." in prompt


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
    assert strip_fences("```\nLine 1\nLine 2\n```") == "Line 1\nLine 2"


def test_strip_fences_preserves_plain_text():
    text = "Plain prompt with `inline code`."
    assert strip_fences(text) == text
