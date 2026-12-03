from app.tagging import looks_like_name, normalize_entities, normalize_tags, split_names, tag_key


def test_tag_key_ignores_case_plurals_and_punctuation():
    assert tag_key("Video Hooks") == tag_key("video-hook") == "video hook"
    assert tag_key("Strategies") == "strategy" and tag_key("business") == "business"


def test_normalize_maps_to_existing_and_styles_new():
    out = normalize_tags(["Loss Aversion", "#Pricing.", "ATS tricks", "Wikipedia", "", "x" * 50], ["loss aversion"])
    assert out == ["loss aversion", "pricing", "ATS tricks"]


def test_normalize_caps_and_dedupes():
    assert normalize_tags([f"t{i}" for i in range(10)] + ["t1"], []) == [f"t{i}" for i in range(6)]
    assert normalize_tags(["hook", "Hooks"], []) == ["hook"]


def test_entities_deduped_and_capped():
    assert normalize_entities(["OpenAI", "openai", " Ashby ", ""] + [f"E{i}" for i in range(9)]) == \
        ["OpenAI", "Ashby", "E0", "E1", "E2", "E3"]


def test_title_case_tags_are_names():
    assert looks_like_name("Perpetual Planet") and looks_like_name("Daniel Kahneman")
    assert not looks_like_name("loss aversion") and not looks_like_name("ATS") and not looks_like_name("Ashby job boards")
    assert split_names(["ocean conservation", "Perpetual Planet", "SEO"]) == (["ocean conservation", "SEO"], ["Perpetual Planet"])
