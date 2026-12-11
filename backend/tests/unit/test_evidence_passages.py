from podflow.extraction.passages import group_evidence_passages, passages_as_markdown


def test_pdf_paragraphs_group_wrapped_lines_and_keep_page_locator():
    text = "A finding spans\ntwo wrapped lines.\n\nA second finding."
    passages = group_evidence_passages(
        "version-a",
        text,
        {"locators": [
            {"kind": "page", "page": 2, "start": 0, "end": len(text)},
        ]},
    )

    assert [passage.text for passage in passages] == [
        "A finding spans two wrapped lines.", "A second finding."
    ]
    assert all(passage.locators[0]["page"] == 2 for passage in passages)
    assert passages_as_markdown("Roadmap", "version-a", passages).count("## Page 2") == 2


def test_docx_table_cells_become_a_markdown_table_with_original_cell_locators():
    text = "Name\n\nValue\n\nAda\n\n42"
    locators = [
        {"kind": "table_cell", "block": 1, "row": 1, "cell": 1, "start": 0, "end": 4},
        {"kind": "table_cell", "block": 1, "row": 1, "cell": 2, "start": 6, "end": 11},
        {"kind": "table_cell", "block": 1, "row": 2, "cell": 1, "start": 13, "end": 16},
        {"kind": "table_cell", "block": 1, "row": 2, "cell": 2, "start": 18, "end": 20},
    ]

    passages = group_evidence_passages("version-b", text, {"locators": locators})

    assert len(passages) == 1
    assert passages[0].text == "| Name | Value |\n| --- | --- |\n| Ada | 42 |"
    assert passages[0].locators == tuple(locators)


def test_markdown_line_locators_are_line_numbers_not_character_offsets():
    text = "# Intro\n\nFirst paragraph.\n\nSecond paragraph."
    passages = group_evidence_passages(
        "version-c", text, {"locators": [{"kind": "lines", "start": 1, "end": 5}]}
    )

    assert [passage.locators for passage in passages] == [
        ({"kind": "lines", "start": 1, "end": 1},),
        ({"kind": "lines", "start": 3, "end": 3},),
        ({"kind": "lines", "start": 5, "end": 5},),
    ]


def test_passage_ids_are_stable_per_version_and_empty_text_has_no_passages():
    metadata = {"locators": []}
    assert group_evidence_passages("v1", "One passage.", metadata) == group_evidence_passages(
        "v1", "One passage.", metadata
    )
    assert group_evidence_passages("v1", "One passage.", metadata)[0].id != (
        group_evidence_passages("v2", "One passage.", metadata)[0].id
    )
    assert group_evidence_passages("v1", " \n", metadata) == []
