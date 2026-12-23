"""Tests for Fast/Deep pipeline orchestration and offline prompt evaluation."""

import json
from pathlib import Path
from unittest.mock import patch

from prompt_enhancer import pipeline
from prompt_enhancer.config import default_config
from prompt_enhancer.evaluator import evaluate_prompt_pair
from prompt_enhancer.profiles import ProfileStore
from prompt_enhancer.providers import EnhanceResult


def test_fast_pipeline_preserves_code_and_uses_one_call(tmp_path: Path):
    cfg = default_config()
    store = ProfileStore(user_dir=tmp_path / "profiles")
    source = "Пофікси:\n```python\nassert 1 == 1\n```\nНе змінюй сигнатуру."

    fake = EnhanceResult(
        text=(
            "Fix this snippet without changing the signature:\n[[PE_KEEP_0]]\n\nReply in Ukrainian."
        ),
        model="gemini-flash-lite-latest",
        provider="gemini",
        input_tokens=40,
        output_tokens=20,
    )
    with patch.object(pipeline, "enhance_prompt_detailed", return_value=fake) as mock_call:
        res = pipeline.run_pipeline(
            cfg,
            source,
            "Ukrainian",
            profile_id="coding_agent",
            pipeline_mode="fast",
            profile_store=store,
        )

    assert mock_call.call_count == 1
    assert res.total_calls == 1
    assert "assert 1 == 1" in res.text
    assert res.estimated_cost_usd is not None


def test_deep_pipeline_runs_two_calls_and_surfaces_ambiguities(tmp_path: Path):
    cfg = default_config()
    store = ProfileStore(user_dir=tmp_path / "profiles")
    analysis_json = json.dumps(
        {
            "objective": "Summarize and expand report",
            "mandatory_requirements": ["Be detailed"],
            "optional_requirements": [],
            "constraints": ["One sentence"],
            "prohibited_actions": [],
            "ambiguities": ["Contradiction: 20 pages vs one sentence."],
            "assumptions": ["User likely wants an executive summary."],
            "complexity": "complex",
        }
    )
    calls = [
        EnhanceResult(
            text=analysis_json,
            model="gemini-flash-lite-latest",
            provider="gemini",
            input_tokens=50,
            output_tokens=60,
        ),
        EnhanceResult(
            text="### Goal\nProduce a concise summary.\n\nReply in Ukrainian.",
            model="gemini-flash-lite-latest",
            provider="gemini",
            input_tokens=110,
            output_tokens=25,
        ),
    ]
    with patch.object(pipeline, "enhance_prompt_detailed", side_effect=calls) as mock_call:
        res = pipeline.run_pipeline(
            cfg,
            "Зроби звіт на 20 сторінок але одним реченням.",
            "Ukrainian",
            profile_id="general",
            pipeline_mode="deep",
            profile_store=store,
        )

    assert mock_call.call_count == 2
    assert res.total_calls == 2
    assert res.input_tokens == 160
    assert res.output_tokens == 85
    assert "Contradiction" in res.ambiguities[0]
    assert len(res.assumptions) == 1


def test_evaluator_dataset_loads_all_9_categories():
    dataset_path = Path(__file__).resolve().parent / "eval_dataset.json"
    dataset = json.loads(dataset_path.read_text(encoding="utf-8"))
    assert len(dataset) == 9

    for item in dataset:
        synthetic_output = (
            f"Do not violate constraints. {item['source']}\n\n"
            f"Reply in {item['expected_reply_language']}."
        )
        report = evaluate_prompt_pair(
            item["source"],
            synthetic_output,
            expected_reply_language=item["expected_reply_language"],
            expected_terms=item["expected_terms"],
        )
        assert report.overall_score >= 0.9, f"Low score for {item['id']}: {report}"
