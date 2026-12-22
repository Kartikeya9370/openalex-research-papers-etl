import pytest

import research_papers_etl as etl


def test_parse_args_defaults_match_project_settings():
    args = etl.parse_args([])

    assert args.search_topic == "renewable energy"
    assert (args.start_year, args.end_year) == (2024, 2026)
    assert args.per_page == 50
    assert args.database == "research_papers_etl.db"


def test_parse_args_accepts_overrides():
    args = etl.parse_args(
        [
            "--search-topic",
            "solar power",
            "--start-year",
            "2020",
            "--end-year",
            "2021",
            "--per-page",
            "200",
            "--database",
            "out.db",
        ]
    )

    assert (args.search_topic, args.start_year, args.end_year) == ("solar power", 2020, 2021)
    assert (args.per_page, args.database) == (200, "out.db")


@pytest.mark.parametrize(
    "argv",
    [
        ["--start-year", "2026", "--end-year", "2024"],
        ["--per-page", "0"],
        ["--per-page", "201"],
    ],
)
def test_parse_args_rejects_invalid_ranges(argv, capsys):
    with pytest.raises(SystemExit) as excinfo:
        etl.parse_args(argv)

    assert excinfo.value.code == 2
    assert "must be" in capsys.readouterr().err
