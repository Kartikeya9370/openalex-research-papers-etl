import sqlite3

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

    with sqlite3.connect(database) as connection:
        rows = connection.execute(
            "SELECT paper_id, title, publication_year FROM research_papers ORDER BY paper_id"
        ).fetchall()
        indexes = connection.execute("PRAGMA index_list(research_papers)").fetchall()

    assert rows == [("W1", "Updated", 2026), ("W2", "Second", 2025)]
    assert any(index[1] == "research_papers_publication_year_idx" for index in indexes)
