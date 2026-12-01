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
