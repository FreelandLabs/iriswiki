from iris_pipeline.config import HARD_ZERO, Pack, all_packs, effective_limits, load_tier, slugify


def test_age8_tier_loads():
    tier = load_tier("age8")
    assert tier.classifier_limits["sexual"] == 0
    assert tier.reading_level.fk_grade_max <= 5


def test_all_packs_are_valid():
    packs = all_packs()
    assert packs, "expected at least one pack file"
    for p in packs:
        assert p.tier == "age8"
        assert len(p.articles) == len(set(p.articles)), f"duplicate titles in {p.pack}"
        assert not set(p.articles) & set(p.exclude_titles), f"{p.pack} includes an excluded title"


def test_overrides_never_loosen_hard_zero():
    tier = load_tier("age8")
    pack = Pack(pack="x", title="x", articles=["A"],
                overrides={"classifier_limits": {"sexual": 3, "self_harm": 2, "scary": 3}})
    limits = effective_limits(tier, pack)
    for key in HARD_ZERO:
        assert limits[key] == 0
    assert limits["scary"] == 2  # capped at 2


def test_slugify():
    assert slugify("Pokémon (video game series)") == "pokemon-video-game-series"
    assert slugify("Für Elise") == "fur-elise"


def test_split_topics_and_even_plan(tmp_path, monkeypatch):
    from iris_pipeline import cli
    from iris_pipeline.config import Pack

    class NoLLM:
        def json(self, *a, **k):
            return {}
    assert cli.split_topics("Dungeons and Dragons", NoLLM()) == ["Dungeons and Dragons"]
    assert cli.split_topics("volcanoes, solar system, and Beethoven", NoLLM()) == ["volcanoes", "solar system", "Beethoven"]

    def pack(name, n):
        return Pack(pack=name, title=name, tier="age8", status="draft", articles=[f"{name} {i}" for i in range(n)])
    monkeypatch.setattr(cli, "_done_in_pack", lambda t, p: t == "volcanoes 0")
    packs = [pack("volcanoes", 30), pack("solar", 30), pack("beethoven", 2)]
    plan = cli._plan(packs, 10, None)
    counts = {p.pack: sum(1 for q, _ in plan if q is p) for p in packs}
    assert len(plan) == 10 and counts == {"volcanoes": 4, "solar": 4, "beethoven": 2}
    assert ("volcanoes 0" not in [t for _, t in plan])


def test_publish_ready_only_publishes_fully_reviewed_packs(tmp_path, monkeypatch):
    import json
    from typer.testing import CliRunner
    from iris_pipeline import cli, config, store

    packs = tmp_path / "packs"; arts = tmp_path / "articles"; packs.mkdir(); arts.mkdir()
    for name in ("done", "half"):
        (packs / f"{name}.yaml").write_text(f"pack: {name}\ntitle: {name}\nstatus: in-review\narticles: [A, B]\n")
    def art(slug, pack, decision):
        (arts / f"{slug}.json").write_text(json.dumps({"slug": slug, "title": slug, "packs": [pack], "review": {"decision": decision}}))
    art("a1", "done", "approved"); art("a2", "done", "rejected"); art("b1", "half", "approved"); art("b2", "half", "pending")
    monkeypatch.setattr(config, "PACKS_DIR", packs); monkeypatch.setattr(cli, "PACKS_DIR", packs)
    monkeypatch.setattr(store, "ARTICLES_DIR", arts)
    res = CliRunner().invoke(cli.app, ["publish-ready", "content/articles/a1.json", "content/articles/b1.json"])
    assert res.exit_code == 0, res.output
    assert "status: published" in (packs / "done.yaml").read_text()
    assert "status: in-review" in (packs / "half.yaml").read_text()
