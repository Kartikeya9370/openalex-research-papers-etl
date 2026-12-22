import sqlite3
from contextlib import closing

import pandas as pd

from research_papers_etl import clean_papers_data, load_to_sqlite, transform_to_dataframe


def _work(paper_id, year=2024, date="2024-01-01", is_oa=True):
    return {
        "id": paper_id,
        "display_name": f"Paper {paper_id}",
        "publication_year": year,
        "publication_date": date,
        "cited_by_count": 1,
        "open_access": {"is_oa": is_oa, "oa_status": None},
    }


def test_clean_fills_text_drops_invalid_rows_and_deduplicates():
    payload = {
        "results": [
            _work("W1"),
            _work("W1"),  # duplicate id
            _work(None),  # no id
            _work("W2", year=None),  # no publication year
            _work("W3", is_oa=None),
        ]
    }

    cleaned = clean_papers_data(transform_to_dataframe(payload))

    assert list(cleaned["paper_id"]) == ["W1", "W3"]
    assert list(cleaned["oa_status"]) == ["Unknown", "Unknown"]
    assert list(cleaned["journal_name"]) == ["Unknown", "Unknown"]
    assert pd.api.types.is_datetime64_any_dtype(cleaned["publication_date"])
    assert pd.api.types.is_bool_dtype(cleaned["is_open_access"])
    assert list(cleaned["is_open_access"]) == [True, False]


def test_missing_open_access_flags_load_as_integers(tmp_path):
    database = tmp_path / "papers.sqlite"
    payload = {"results": [_work("W1", is_oa=True), _work("W2", is_oa=None)]}

    load_to_sqlite(clean_papers_data(transform_to_dataframe(payload)), str(database))

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT paper_id, is_open_access, typeof(is_open_access) "
            "FROM research_papers ORDER BY paper_id"
        ).fetchall()

    assert rows == [("W1", 1, "integer"), ("W2", 0, "integer")]
