import pandas as pd

from research_papers_etl import PAPER_COLUMNS, SEARCH_TOPIC, transform_to_dataframe


def test_transform_flattens_nested_openalex_fields(sample_payload):
    frame = transform_to_dataframe(sample_payload)

    assert len(frame) == 3
    first = frame.iloc[0]
    assert first["paper_id"] == "https://openalex.org/W100000001"
    assert first["title"] == "Sample paper on grid-scale storage"
    assert first["first_author"] == "Ada Example"
    assert first["author_count"] == 2
    # I1 appears on both authorships but is counted once.
    assert first["institutions_count"] == 2
    assert first["is_open_access"]
    assert first["oa_status"] == "gold"
    assert first["journal_name"] == "Sample Energy Journal"
    assert first["paper_url"] == "https://example.org/papers/1"
    assert first["search_topic"] == SEARCH_TOPIC

    # A null source leaves journal_name empty instead of failing.
    assert pd.isna(frame.iloc[1]["journal_name"])
    assert frame.iloc[1]["institutions_count"] == 0
    assert frame.iloc[2]["institutions_count"] == 2


def test_transform_tolerates_explicit_nulls_in_nested_objects():
    payload = {
        "results": [
            {
                "id": "https://openalex.org/W9",
                "display_name": "Sparse record",
                "publication_year": 2024,
                "publication_date": "2024-02-02",
                "open_access": None,
                "primary_location": None,
                "authorships": [{"author": None, "institutions": None}],
            },
            {
                "id": "https://openalex.org/W10",
                "display_name": "No authorships",
                "publication_year": 2025,
                "publication_date": "2025-02-02",
                "authorships": None,
            },
        ]
    }

    frame = transform_to_dataframe(payload)

    assert list(frame["paper_id"]) == ["https://openalex.org/W9", "https://openalex.org/W10"]
    assert pd.isna(frame.iloc[0]["first_author"])
    assert frame.iloc[0]["author_count"] == 1
    assert frame.iloc[0]["institutions_count"] == 0
    assert pd.isna(frame.iloc[0]["paper_url"])
    assert pd.isna(frame.iloc[0]["is_open_access"])
    assert frame.iloc[1]["author_count"] == 0


def test_transform_keeps_schema_for_empty_results():
    frame = transform_to_dataframe({"results": []})

    assert frame.empty
    assert list(frame.columns) == PAPER_COLUMNS
    assert len(PAPER_COLUMNS) == 15
