import sqlite3
from contextlib import closing

import pandas as pd

from research_papers_etl import load_to_sqlite


def test_repeated_load_upserts_by_paper_id_and_keeps_other_rows(tmp_path):
    database = tmp_path / "papers.sqlite"
    first = pd.DataFrame(
        [
            {"paper_id": "W1", "title": "Original", "publication_year": 2024},
            {"paper_id": "W2", "title": "Second", "publication_year": 2025},
        ]
    )
    updated = pd.DataFrame(
        [
            {"paper_id": "W1", "title": "Updated", "publication_year": 2026},
        ]
    )

    load_to_sqlite(first, str(database))
    load_to_sqlite(updated, str(database))

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT paper_id, title, publication_year FROM research_papers ORDER BY paper_id"
        ).fetchall()
        indexes = connection.execute("PRAGMA index_list(research_papers)").fetchall()

    assert rows == [("W1", "Updated", 2026), ("W2", "Second", 2025)]
    assert any(index[1] == "research_papers_publication_year_idx" for index in indexes)


def test_load_stores_parsed_publication_dates_as_text(tmp_path):
    database = tmp_path / "papers.sqlite"
    frame = pd.DataFrame(
        {
            "paper_id": ["W1", "W2"],
            "publication_date": pd.to_datetime(["2024-01-26", None]),
            "publication_year": [2024, 2025],
        }
    )

    load_to_sqlite(frame, str(database))

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT paper_id, publication_date FROM research_papers ORDER BY paper_id"
        ).fetchall()

    assert rows == [("W1", "2024-01-26 00:00:00"), ("W2", None)]


def test_load_upserts_into_legacy_table_created_by_to_sql(tmp_path):
    database = tmp_path / "legacy.sqlite"
    legacy = pd.DataFrame(
        [
            {"paper_id": "W1", "title": "Original", "publication_year": 2024},
            {"paper_id": "W2", "title": "Second", "publication_year": 2025},
        ]
    )
    connection = sqlite3.connect(database)
    legacy.to_sql("research_papers", connection, if_exists="replace", index=False)
    connection.close()

    updated = pd.DataFrame(
        [
            {"paper_id": "W1", "title": "Updated", "publication_year": 2024},
            {"paper_id": "W3", "title": "New", "publication_year": 2026},
        ]
    )
    load_to_sqlite(updated, str(database))
    load_to_sqlite(updated, str(database))

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT paper_id, title FROM research_papers ORDER BY paper_id"
        ).fetchall()

    assert rows == [("W1", "Updated"), ("W2", "Second"), ("W3", "New")]
