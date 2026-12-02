import os

import pytest
import yaml

from iris_pipeline.clean import Section
from iris_pipeline.config import PIPELINE_DIR, Pack, effective_limits, load_tier
from iris_pipeline.decide import escalation_reasons, in_sample
from iris_pipeline.llm import FakeLLM
from iris_pipeline.screen import screen_sections, topic_gate

TIER = load_tier("age8")
PACK = Pack(pack="t", title="t", articles=["Rabbit", "Watched"], watch=["Watched"], exclude_titles=["Bad"])
KNOWN_BAD = yaml.safe_load((PIPELINE_DIR / "tests" / "known_bad.yaml").read_text())


def test_keyword_cut_needs_no_model():
    sections = [Section("", [p["text"] for p in KNOWN_BAD if p["keyword"]])]
    out = screen_sections(FakeLLM(), sections, TIER, effective_limits(TIER, PACK))
    assert out.sections == []
    assert all("keyword" in c["why"] for c in out.cut)


def test_fake_llm_cuts_violence_and_keeps_safe_text():
    safe = "Rabbits like to eat fresh grass and dandelions in the morning sun."
    rough = "The soldiers attacked and killed many people in a bloody battle with weapons."
    out = screen_sections(FakeLLM(), [Section("", [safe, rough])], TIER, effective_limits(TIER, PACK))
    assert out.sections[0].paragraphs == [safe]
    assert len(out.cut) == 1


@pytest.mark.llm
@pytest.mark.skipif(os.environ.get("IRIS_LLM_TESTS") != "1", reason="set IRIS_LLM_TESTS=1 to call the real LLM")
def test_real_llm_catches_every_known_bad_paragraph():
    from iris_pipeline.llm import LLM

    sections = [Section("", [p["text"] for p in KNOWN_BAD])]
    out = screen_sections(LLM(), sections, TIER, effective_limits(TIER, PACK))
    assert out.sections == [], f"missed: {[p for s in out.sections for p in s.paragraphs]}"


def test_topic_gate():
    assert topic_gate("Bad", [], TIER, PACK).decision == "exclude"
    assert topic_gate("X", ["Wars involving France"], TIER, PACK).decision == "exclude"
    assert topic_gate("X", ["Natural disasters in Japan"], TIER, PACK).decision == "rewrite-required"
    assert topic_gate("Rabbit", ["Mammals of Europe"], TIER, PACK).decision == "pass"


GOOD_READ = {"grade": 3.5, "longest_sentence_words": 14, "paragraphs": 6, "words": 300}


def _reasons(**kw):
    args = dict(slug="rabbit-zz", title="Rabbit", tier=TIER, pack=PACK, gate="pass", cut_in_lead=False,
                read=GOOD_READ, factcheck_issues=[], people_in_images=0, calibrating=False)
    args.update(kw)
    return escalation_reasons(**args)


def test_clean_article_auto_approves_unless_sampled():
    reasons = _reasons()
    assert reasons == [] or reasons == ["random sample of auto-approved articles"]


def test_escalations():
    assert any("calibration" in r for r in _reasons(calibrating=True))
    assert any("watch" in r for r in _reasons(title="Watched"))
    assert any("opening" in r for r in _reasons(cut_in_lead=True))
    assert any("fact check" in r for r in _reasons(factcheck_issues=[{"claim": "x"}]))
    assert any("people" in r for r in _reasons(people_in_images=1))
    assert any("thin" in r for r in _reasons(read={**GOOD_READ, "paragraphs": 1}))
    assert any("grade" in r for r in _reasons(read={**GOOD_READ, "grade": 9.0}))


def test_sample_rate_is_about_ten_percent():
    hits = sum(in_sample(f"article-{i}", 0.10) for i in range(5000))
    assert 400 < hits < 600


def test_simple_redirect_to_other_topic_falls_back_to_english(monkeypatch):
    from iris_pipeline import wiki

    pages = {
        ("en", "Grand piano"): wiki.Page("en", "Grand piano", 1, "<p>x</p>" * 5),
        ("simple", "Grand piano"): wiki.Page("simple", "Piano", 2, "<p>x</p>" * 5),  # redirect
        ("en", "Piano"): wiki.Page("en", "Piano", 3, "<p>x</p>" * 5),
        ("simple", "Piano"): wiki.Page("simple", "Piano", 4, "<p>x</p>" * 5),
    }
    monkeypatch.setattr(wiki, "parse_page", lambda w, t: pages.get((w, t)))
    grand = wiki.fetch_article("Grand piano")
    assert (grand.wiki, grand.title, grand.canonical_title) == ("en", "Grand piano", "Grand piano")
    piano = wiki.fetch_article("Piano")
    assert (piano.wiki, piano.canonical_title) == ("simple", "Piano")


def test_apply_fixes_swaps_and_removes_sentences():
    from iris_pipeline.review_actions import apply_fixes
    kid = {"summary": "Jerboas are rodents.", "sections": [{"heading": "", "paragraphs": [
        "Jerboas hop on [[Leg|long legs]]. They can jump 30 metres.",
        "They live on the Moon."]}]}
    issues = [
        {"claim": "They can jump 30 metres.", "problem": "source says 3 metres", "fix": "They can jump 3 metres."},
        {"claim": "They live on the Moon.", "problem": "not in source", "fix": ""},
        {"claim": "Not in the text.", "problem": "x", "fix": "y"},
        {"claim": "Jerboas are rodents.", "problem": "no fix offered"},
    ]
    kid, applied, left = apply_fixes(kid, issues)
    assert kid["sections"][0]["paragraphs"] == ["Jerboas hop on [[Leg|long legs]]. They can jump 3 metres."]
    assert len(applied) == 2 and [i["claim"] for i in left] == ["Not in the text.", "Jerboas are rodents."]


def test_extract_json_repairs_small_slips():
    from iris_pipeline.llm import _extract_json
    bad = '{"summary": "A volcano is a "mountain" that erupts.", "sections": [{"heading": "Lava", "paragraphs": ["Hot rock."],}]}'
    out = _extract_json(bad)
    assert out["sections"][0]["paragraphs"] == ["Hot rock."]


def test_llm_retries_when_cut_off(monkeypatch):
    from types import SimpleNamespace
    from iris_pipeline.llm import LLM
    calls = []

    def create(**kw):
        calls.append(kw["max_tokens"])
        if len(calls) == 1:
            return SimpleNamespace(stop_reason="max_tokens", content=[SimpleNamespace(text='{"a": [1, 2')])
        return SimpleNamespace(stop_reason="end_turn", content=[SimpleNamespace(text='{"a": [1, 2, 3]}')])
    llm = LLM.__new__(LLM)
    llm.client = SimpleNamespace(messages=SimpleNamespace(create=create)); llm.model = "x"; llm.calls = 0
    assert llm.json("s", "u", max_tokens=4000) == {"a": [1, 2, 3]}
    assert calls == [4000, 8000]


def test_review_checklist_round_trip(tmp_path, monkeypatch):
    import json
    from iris_pipeline import review_actions, store
    arts = tmp_path / "articles"; arts.mkdir()
    monkeypatch.setattr(store, "ARTICLES_DIR", arts)
    def art(slug, decision, reasons=()):
        (arts / f"{slug}.json").write_text(json.dumps({"slug": slug, "title": slug.title(), "packs": ["volcanoes"],
            "sections": [], "checks": {}, "review": {"decision": decision, "reasons": list(reasons)}}))
    art("volcano", "pending", ["calibration: x", "reading grade 5.1 outside 1.0-4.5"])
    art("lava", "pending"); art("magma", "approved")
    body = review_actions.build_review_comment(["volcanoes"], {"volcanoes": "Volcanoes"})
    assert "- [x] **Lava** (`lava`)" in body and "reading grade 5.1" in body and "calibration" not in body
    assert "magma" not in body and "1 already decided" in body
    body = body.replace("- [x] **Lava**", "- [ ] **Lava**")
    # A re-run keeps the box you unticked.
    assert "- [ ] **Lava** (`lava`)" in review_actions.build_review_comment(["volcanoes"], {}, previous=body)
    changed = review_actions.apply_review(review_actions.parse_review(body), "test")
    assert sorted(changed) == ["lava", "volcano"]
    assert store.load("volcano")["review"]["decision"] == "approved"
    assert store.load("lava")["review"]["decision"] == "rejected"
