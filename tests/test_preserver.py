"""Tests for deterministic technical content preservation and fidelity verification."""

from prompt_enhancer.preserver import (
    protect_technical_content,
    restore_technical_content,
    verify_fidelity,
)


def test_protects_and_restores_code_url_paths_and_tracebacks():
    source = (
        "Виправ баг у C:\\app\\orders\\client.py на основі https://example.com/docs:\n"
        "```python\n"
        "def run(x):\n"
        "    return x['items'][0]\n"
        "```\n"
        "Traceback (most recent call last):\n"
        '  File "client.py", line 10, in run\n'
        "    return x['items'][0]\n"
        "KeyError: 'items'\n"
        "Також перевір /etc/app/settings.yaml."
    )
    bundle = protect_technical_content(source)
    assert len(bundle.items) >= 4
    assert "[[PE_KEEP_0]]" in bundle.masked_text
    assert "def run(x):" not in bundle.masked_text

    # Simulated LLM response keeping placeholders
    simulated = (
        "Fix the bug in [[PE_KEEP_2]] using [[PE_KEEP_1]]:\n"
        "[[PE_KEEP_0]]\n[[PE_KEEP_3]]\nCheck [[PE_KEEP_4]]."
    )
    restored, warnings = restore_technical_content(simulated, bundle)
    assert warnings == []
    assert "def run(x):" in restored
    assert "KeyError: 'items'" in restored
    assert "https://example.com/docs" in restored
    assert "C:\\app\\orders\\client.py" in restored
    assert "/etc/app/settings.yaml" in restored


def test_restores_dropped_items_in_appendix():
    source = "Check:\n```yaml\nmode: strict\n```"
    bundle = protect_technical_content(source)
    restored, warnings = restore_technical_content("Check the YAML config.", bundle)
    assert len(warnings) == 1
    assert "### Preserved Technical Details" in restored
    assert "mode: strict" in restored


def test_verify_fidelity_flags_missing_identifiers_and_negatives():
    source = "Не змінюй функцію `fetch_orders` і перевір логіку."
    generated = "Review the function logic."
    warnings = verify_fidelity(source, generated)
    assert any("fetch_orders" in w for w in warnings)
    assert any("negative restriction" in w for w in warnings)
