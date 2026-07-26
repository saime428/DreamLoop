from __future__ import annotations

import json
import sys
from collections import Counter
from types import SimpleNamespace

import pytest

from dreamloop.analysis import (
    AnalysisIncomplete,
    OpenAICompatibleAnalyzer,
    ai_status,
    default_ai_config,
    load_ai_config,
    normalize_analysis,
    save_ai_config,
)
from dreamloop.core import DreamLoop, counter_items, normalize_language
from dreamloop.images import default_image_config, image_status, load_image_config

CORRUPT_CONFIGS = [
    '{"ai": {"provider": "deepseek"',
    '["top", "level", "array"]',
    '{"ai": "deepseek", "image": "local_card"}',
]


def _write_config(tmp_path, text: str) -> None:
    config_dir = tmp_path / ".dreamloop"
    config_dir.mkdir(parents=True, exist_ok=True)
    (config_dir / "config.json").write_text(text, encoding="utf-8")


@pytest.mark.parametrize("text", CORRUPT_CONFIGS)
def test_corrupt_config_falls_back_to_defaults_without_raising(tmp_path, text):
    _write_config(tmp_path, text)

    assert load_ai_config(tmp_path) == default_ai_config("ollama")
    assert load_image_config(tmp_path) == default_image_config("local_card")
    assert ai_status(tmp_path).provider == "ollama"
    assert image_status(tmp_path).provider == "local_card"


def test_save_ai_config_over_corrupt_file_writes_valid_json_atomically(tmp_path):
    _write_config(tmp_path, '{"ai": {"provider": "deepseek"')

    path = save_ai_config(tmp_path, provider="deepseek", model="deepseek-v4-flash")

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["ai"]["provider"] == "deepseek"
    assert payload["ai"]["model"] == "deepseek-v4-flash"
    assert not list(path.parent.glob(f".{path.name}.*"))


def test_save_ai_config_preserves_other_sections(tmp_path):
    _write_config(tmp_path, '{"image": {"provider": "local_comfyui"}}')

    path = save_ai_config(tmp_path, provider="ollama")

    payload = json.loads(path.read_text(encoding="utf-8"))
    assert payload["image"] == {"provider": "local_comfyui"}
    assert payload["ai"]["provider"] == "ollama"


def _fake_openai(monkeypatch, content: str) -> None:
    def create(**_kwargs):
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])

    client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=create))
    )
    monkeypatch.setitem(
        sys.modules, "openai", SimpleNamespace(OpenAI=lambda api_key, base_url: client)
    )


@pytest.mark.parametrize(
    "content",
    ["not json at all", '{"truncated": ', '["a", "json", "array"]'],
)
def test_model_invalid_json_raises_analysis_incomplete(monkeypatch, content):
    _fake_openai(monkeypatch, content)
    analyzer = OpenAICompatibleAnalyzer(
        provider="test",
        model="test-model",
        base_url="http://example.invalid/v1",
        api_key="test-key",
        response_format={"type": "json_object"},
    )

    with pytest.raises(AnalysisIncomplete):
        analyzer._request([{"role": "user", "content": "hello"}])


def test_init_is_cached_per_instance_and_force_rebuilds(tmp_path):
    loop = DreamLoop(tmp_path)
    loop.init()
    exports = loop.data_dir / "exports"
    exports.rmdir()

    loop.init()
    loop.list_dreams()
    assert not exports.exists()

    loop.init(force=True)
    assert exports.is_dir()


def _legacy_feedback_summary(loop: DreamLoop, language: str):
    # Pre-JOIN implementation of feedback_summary, kept verbatim as the
    # semantic reference for the equivalence test below.
    rating_counts: Counter[str] = Counter()
    resonant_themes: Counter[str] = Counter()
    with loop._connect() as db:
        rows = db.execute(
            "SELECT * FROM user_feedback WHERE analysis_language = ?",
            (normalize_language(language),),
        ).fetchall()
    for row in rows:
        try:
            dream = loop.get_dream(int(row["dream_id"]), language=language)
        except KeyError:
            continue
        analysis = dream.get("analysis") or {}
        if not analysis:
            continue
        rating_counts[row["rating"]] += 1
        if row["rating"] != "resonates":
            continue
        resonant_themes.update(analysis.get("themes", []))
    return {
        "ratings": counter_items(rating_counts),
        "resonant_themes": counter_items(resonant_themes),
    }


def _insert_feedback(loop: DreamLoop, dream_id: int, rating: str) -> None:
    with loop._connect() as db:
        db.execute(
            """
            INSERT INTO user_feedback (
                dream_id, analysis_language, interpretation_index, rating, reason, created_at
            ) VALUES (?, 'en', 0, ?, '', '2026-07-01T00:00:00')
            """,
            (dream_id, rating),
        )


def test_feedback_summary_join_matches_legacy_per_dream_semantics(tmp_path):
    loop = DreamLoop(tmp_path)
    valid_id = loop.add_dream_with_analysis(
        "I crossed a bridge over calm water.",
        {
            "emotional_tone": "calm",
            "symbols": ["bridge"],
            "themes": ["crossing", "calm water"],
            "summary": "An English analysis about crossing a calm threshold in waking life.",
            "confidence": 0.8,
        },
        language="en",
    )
    loop.add_feedback(valid_id, language="en", rating="resonates")
    loop.add_feedback(valid_id, language="en", rating="resonates")
    loop.add_feedback(valid_id, language="en", rating="not_accurate")

    # Feedback on a dream without any stored analysis must be skipped.
    unanalyzed_id = loop.add_dream("A dream that was never analyzed.")
    _insert_feedback(loop, unanalyzed_id, "resonates")

    # Feedback whose stored analysis is mislabeled (Chinese text stored in an
    # 'en' row) must be dropped by the language_valid re-check.
    mislabeled_id = loop.add_dream("Another doorway dream.")
    bad = normalize_analysis(
        {"summary": "这条记录虽然标记为英文，但实际内容明显全部使用中文。", "themes": ["中文主题"]}
    )
    with loop._connect() as db:
        db.execute(
            """
            INSERT INTO dream_analyses (
                dream_id, language, emotional_tone, symbols_json, themes_json, summary, confidence, raw_json
            ) VALUES (?, 'en', ?, ?, ?, ?, ?, ?)
            """,
            (
                mislabeled_id,
                bad["emotional_tone"],
                json.dumps(bad["symbols"], ensure_ascii=False),
                json.dumps(bad["themes"], ensure_ascii=False),
                bad["summary"],
                bad["confidence"],
                bad["raw_json"],
            ),
        )
    _insert_feedback(loop, mislabeled_id, "resonates")

    summary = loop.feedback_summary(language="en")

    assert summary == _legacy_feedback_summary(loop, "en")
    assert summary["ratings"] == [
        {"name": "resonates", "count": 2},
        {"name": "not_accurate", "count": 1},
    ]
    assert summary["resonant_themes"] == [
        {"name": "calm water", "count": 2},
        {"name": "crossing", "count": 2},
    ]
