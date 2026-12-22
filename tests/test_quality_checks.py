import pandas as pd

from research_papers_etl import quality_check_papers, transform_to_dataframe


def test_quality_report_passes_for_unique_ids_valid_dates_and_matching_rows():
    frame = pd.DataFrame(
        {
            "paper_id": ["https://openalex.org/W1", "https://openalex.org/W2"],
            "publication_date": ["2025-01-02", "2024-12-31"],
        }
    )

    report = quality_check_papers(frame, expected_rows=2)

    assert report == {
        "ok": True,
        "row_count": 2,
        "missing_ids": 0,
        "duplicate_ids": 0,
        "invalid_dates": 0,
        "issues": [],
    }


def test_quality_report_names_null_ids_duplicates_invalid_dates_and_row_drift():
    frame = pd.DataFrame(
        {
            "paper_id": ["https://openalex.org/W1", "https://openalex.org/W1", None],
            "publication_date": ["2025-01-02", "not-a-date", None],
        }
    )

    report = quality_check_papers(frame, expected_rows=4)

    assert report["ok"] is False
    assert report["missing_ids"] == 1
    assert report["duplicate_ids"] == 1
    assert report["invalid_dates"] == 2
    assert report["issues"] == [
        "1 row(s) have no paper_id; check OpenAlex work IDs",
        "1 duplicate paper_id value(s); deduplicate the API results",
        "2 row(s) have missing or invalid publication_date; inspect source records",
        "row-count drift: expected 4 transformed row(s) from API results, got 3",
    ]


def test_quality_report_handles_missing_required_columns():
    report = quality_check_papers(pd.DataFrame({"title": ["Untitled"]}), expected_rows=1)

    assert report["ok"] is False
    assert report["issues"] == [
        "missing required column 'paper_id'",
        "missing required column 'publication_date'",
    ]


def test_quality_report_flags_empty_api_results():
    frame = transform_to_dataframe({"results": []})

    report = quality_check_papers(frame, expected_rows=0)

    assert report["ok"] is False
    assert report["issues"] == [
        "no papers to load: OpenAlex returned 0 results; widen --search-topic or the year range"
    ]
