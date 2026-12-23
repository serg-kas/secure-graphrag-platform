"""Tests for rule-based entity extraction."""

from __future__ import annotations

from ingestion.extractor import entity_id_of, extract_entities_rule_based


def test_finds_org_ooo() -> None:
    ents = extract_entities_rule_based("Договор заключён с ООО «Ромашка» от 2026-01-01.")
    assert len(ents) == 1
    assert ents[0].type == "ORG"
    assert "Ромашка" in ents[0].name


def test_finds_multiple_orgs() -> None:
    ents = extract_entities_rule_based(
        "АО Газпром и ПАО Сбербанк заключили соглашение. ООО Вектор — субподрядчик."
    )
    names = {e.name for e in ents}
    assert any("Газпром" in n for n in names)
    assert any("Сбербанк" in n for n in names)
    assert any("Вектор" in n for n in names)


def test_dedup() -> None:
    text = "ООО Ромашка ... ООО Ромашка ... ООО Ромашка"
    ents = extract_entities_rule_based(text)
    assert len(ents) == 1


def test_no_entities_in_clean_text() -> None:
    ents = extract_entities_rule_based("Просто текст без организаций и реквизитов.")
    assert ents == []


def test_entity_id_deterministic() -> None:
    assert entity_id_of("ORG", "ООО Ромашка") == entity_id_of("ORG", "ООО Ромашка")
    assert entity_id_of("ORG", "ООО Ромашка") != entity_id_of("ORG", "ООО Лютик")
