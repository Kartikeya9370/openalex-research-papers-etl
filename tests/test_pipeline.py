import sqlite3
from contextlib import closing

import pytest

import research_papers_etl as etl


@pytest.fixture
def offline_etl(monkeypatch, tmp_path, sample_payload):
    """Run main() against the fixture payload and restore module-level settings afterwards.

    The working directory is switched to tmp_path so nothing can touch the committed
    sample database, even if a database path is ignored.
    """
    monkeypatch.chdir(tmp_path)
    for name in ("SEARCH_TOPIC", "START_YEAR", "END_YEAR", "PER_PAGE", "DB_NAME"):
        monkeypatch.setattr(etl, name, getattr(etl, name))
    monkeypatch.setattr(etl, "extract_papers", lambda: sample_payload)
    return etl


def test_main_loads_fixture_into_requested_database(offline_etl, tmp_path):
    database = tmp_path / "custom.sqlite"

    exit_code = offline_etl.main(offline_etl.parse_args(["--database", str(database)]))

    assert exit_code == 0
    assert database.exists()
    assert not (tmp_path / "research_papers_etl.db").exists()

    with closing(sqlite3.connect(database)) as connection:
        rows = connection.execute(
            "SELECT paper_id, publication_date, is_open_access, journal_name, doi "
            "FROM research_papers ORDER BY paper_id"
        ).fetchall()

    assert rows == [
        (
            "https://openalex.org/W100000001",
            "2024-01-26 00:00:00",
            1,
            "Sample Energy Journal",
            "https://doi.org/10.0000/sample.1",
        ),
        ("https://openalex.org/W100000002", "2024-06-01 00:00:00", 0, "Unknown", "Unknown"),
        (
            "https://openalex.org/W100000003",
            "2025-03-15 00:00:00",
            1,
            "Sample Solar Letters",
            "https://doi.org/10.0000/sample.3",
        ),
    ]


def test_main_is_repeatable_without_duplicates(offline_etl, tmp_path):
    database = tmp_path / "papers.sqlite"
    args = offline_etl.parse_args(["--database", str(database)])

    assert offline_etl.main(args) == 0
    assert offline_etl.main(args) == 0

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("SELECT COUNT(*) FROM research_papers").fetchone() == (3,)


def test_main_returns_nonzero_when_extract_fails(offline_etl, tmp_path, monkeypatch):
    def failing_extract():
        raise ConnectionError("network down")

    monkeypatch.setattr(offline_etl, "extract_papers", failing_extract)
    database = tmp_path / "papers.sqlite"

    assert offline_etl.main(offline_etl.parse_args(["--database", str(database)])) == 1
    assert not database.exists()
