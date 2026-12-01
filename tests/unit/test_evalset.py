import json

import pytest

from patentpath.retrieval.evalset import (
    Case,
    first_hit,
    load_cases,
    matches,
    summarise,
)


def test_the_question_set_is_read_line_by_line(tmp_path):
    path = tmp_path / "retrieval_set.jsonl"
    rows = [
        {"q": "What is Section 3(k)?", "expect": [{"doc": "patents_act"}]},
        "TODO: add a verified question",
        {"q": "Will my patent be granted?", "expect": []},
    ]

    path.write_text(
        "\n".join(row if isinstance(row, str) else json.dumps(row) for row in rows),
        encoding="utf-8",
    )

    cases = load_cases(path)

    assert len(cases) == 2
    assert cases[0].q == "What is Section 3(k)?"
    assert cases[1].answerable is False

    path.write_text(
        '{"q": "valid", "expect": []}\n{invalid json}\n',
        encoding="utf-8",
    )

    with pytest.raises(ValueError, match="line 2"):
        load_cases(path)


def test_a_hit_needs_the_right_document_and_the_right_page():
    expected = {"doc": "PATENTS_ACT", "page": 10}

    wrong_document = {
        "document": "Schedule_1.pdf",
        "page_no": 10,
        "page_end": 10,
    }
    wrong_page = {
        "document": "The_Patents_Act_1970.pdf",
        "page_no": 8,
        "page_end": 9,
    }
    correct = {
        "document": "The_Patents_Act_1970.pdf",
        "page_no": 10,
        "page_end": 10,
    }

    assert not matches(expected, wrong_document)
    assert not matches(expected, wrong_page)
    assert matches(expected, correct)

    case = Case(q="What does Section 3(k) exclude?", expect=[expected])
    assert first_hit(case, [wrong_document, correct]) == 2
    assert first_hit(case, [wrong_document, wrong_page]) is None

    whole_document = {"doc": "patents_act"}
    assert matches(whole_document, wrong_page)


def test_document_path_can_match():
    expected = {"doc": "patents_act"}
    row = {
        "path": "data/raw/ip-india-cgpdtm/The_Patents_Act_1970.pdf",
        "page_no": 1,
        "page_end": 20,
    }
    assert matches(expected, row)


def test_hit_rate_and_mrr():
    assert summarise([1, 2, None, 6], k=5) == {
        "hit": 0.5,
        "mrr": 0.417,
    }
    assert summarise([]) == {"hit": 0.0, "mrr": 0.0}
