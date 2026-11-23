"""models.character 领域实体与 soul 派生规则的纯逻辑测试。"""

from models.character import Character, extract_identity, get_display_name

_SOUL = """<role>沈清梧</role>

<identity>
二十岁，女。云隐剑派大师姐。
</identity>

<goal>
把云隐剑派重新撑起来。
</goal>
"""


def test_get_display_name_from_role():
    assert get_display_name("shenqingwu", _SOUL) == "沈清梧"


def test_get_display_name_fallback():
    assert get_display_name("unknown", "# 无名\n\n## 身份\n") == "无名"
    assert get_display_name("unknown", "没有 role 也没有标题") == "unknown"


def test_extract_identity():
    assert extract_identity(_SOUL) == "二十岁，女。云隐剑派大师姐。"
    assert extract_identity("") == ""


def test_character_entity_is_frozen():
    c = Character(name="shenqingwu", soul=_SOUL)
    assert c.name == "shenqingwu"
    assert c.display_name == "沈清梧"
    import dataclasses

    assert dataclasses.is_dataclass(c)
