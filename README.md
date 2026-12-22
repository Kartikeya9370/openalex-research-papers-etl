# OpenAlex Research Papers ETL Pipeline

[![CI](https://github.com/Kartikeya9370/openalex-research-papers-etl/actions/workflows/ci.yml/badge.svg)](https://github.com/Kartikeya9370/openalex-research-papers-etl/actions/workflows/ci.yml)

This repository contains a coursework ETL project built in Python. The pipeline extracts scholarly research paper metadata from the OpenAlex API, transforms nested JSON records into a clean tabular structure, loads the final dataset into SQLite, and validates the loaded data with SQL queries.

## Project Overview

The project focuses on research papers related to **renewable energy**. OpenAlex was used as the source system because it provides rich scholarly metadata, including publication details, citation counts, open-access status, journal/source information, authorship data, and institutional affiliations.

The main technical challenge was transforming nested API responses into an analysis-ready relational table. The final pipeline extracts, transforms, cleans, loads, and validates the data in a modular Python workflow.

## Results

Figures from the run documented in the report (`Kartikeya_Abhay_Shaha_ETL_Report.pdf`, April 2026). The same 50 rows are in the committed sample database `research_papers_etl.db`.

| Metric | Value |
|---|---|
| Papers extracted / after cleaning | 50 / 50 |
| Columns in the final table | 15 |
| Publication years | 2024 (46 papers), 2025 (4 papers) |
| Open-access papers | 32 of 50 |
| Average citations | 147.04 |
| Most cited paper | *The renewable energy role in the global energy Transformations* (*Renewable energy focus*), 1,396 citations |

Open-access status in the sample database: 18 closed, 13 hybrid, 12 gold, 5 diamond, 2 green.

Citation counts and search results change over time, so a new run returns different numbers.

## Architecture

```mermaid
flowchart LR
    API["OpenAlex Works API"] -->|"requests, retries, backoff"| EXT["Extract: raw JSON"]
    EXT --> TRF["Transform: flatten nested JSON into 15 columns"]
    TRF --> QC{"Quality checks: IDs, dates, duplicates, row count"}
    QC -->|"issues found"| FAIL["Log failure summary, exit 1"]
    QC -->|"ok"| CLN["Clean: types, Unknown fill, de-duplicate"]
    CLN --> DB[("SQLite: research_papers, upsert by paper_id")]
    DB --> VAL["Validate: SQL preview and summary queries"]
```

Everything lives in one script, `research_papers_etl.py`, with one function per stage: `extract_papers`, `transform_to_dataframe`, `quality_check_papers`, `clean_papers_data`, `load_to_sqlite`, then `read_from_sqlite` and `get_sql_summary` for validation. `main()` runs them in order and logs a failure summary naming the stage if any of them raises.

## Repository Contents

| File | Description |
|---|---|
| `research_papers_etl.py` | Main Python ETL script |
| `tests/` | Offline pytest suite with a small synthetic OpenAlex fixture in `tests/fixtures/` |
| `research_papers_etl.db` | Sample output: the 50-paper SQLite database from the report run |
| `Kartikeya_Abhay_Shaha_ETL_Report.pdf` | Coursework report documenting the project |
| `requirements.txt` | Pinned runtime dependencies |
| `requirements-dev.txt` | Runtime dependencies plus pytest and ruff |
| `pyproject.toml` | ruff and pytest configuration |
| `.github/workflows/ci.yml` | GitHub Actions: formatting, lint and tests |
| `.gitignore` / `.gitattributes` | Files excluded from version control; binary handling for the PDF and database |

## ETL Workflow

The pipeline follows five main stages:

1. **Extract**  
   Retrieves article metadata from the OpenAlex Works API using the search topic `renewable energy`.

2. **Transform**  
   Converts nested JSON records into a flat tabular format. The transformation extracts fields such as title, publication year, citation count, open-access status, journal name, first author, author count, institution count, DOI, and paper URL.

3. **Clean**  
   Standardizes dates and numeric fields, fills missing text values, handles missing open-access flags, removes invalid records, and drops duplicate papers.

4. **Load**  
   Loads papers into an indexed SQLite table keyed by OpenAlex paper ID. Repeated runs update existing papers instead of replacing the table or creating duplicate rows.

5. **Validate**  
   Runs SQL queries to preview loaded records and generate summary statistics.

## Output Schema

Table `research_papers`, one row per OpenAlex work:

| Column | SQLite type | Source in the OpenAlex work record |
|---|---|---|
| `paper_id` | TEXT, primary key | `id` |
| `title` | TEXT | `display_name` |
| `publication_year` | INTEGER (indexed) | `publication_year` |
| `publication_date` | TEXT (`YYYY-MM-DD HH:MM:SS`) | `publication_date` |
| `cited_by_count` | INTEGER | `cited_by_count` |
| `is_open_access` | INTEGER (0/1) | `open_access.is_oa` |
| `oa_status` | TEXT | `open_access.oa_status` |
| `journal_name` | TEXT | `primary_location.source.display_name` |
| `first_author` | TEXT | `authorships[0].author.display_name` |
| `author_count` | INTEGER | number of `authorships` |
| `institutions_count` | INTEGER | unique `authorships[].institutions[].id` |
| `language` | TEXT | `language` |
| `doi` | TEXT | `doi` |
| `paper_url` | TEXT | `primary_location.landing_page_url` |
| `search_topic` | TEXT | the `--search-topic` used for the run |

Missing text values are stored as `Unknown`. The committed sample database was written by the first version of the script (`df.to_sql`), so its table has no primary key; the loader adds a unique index on `paper_id` to such tables so upserts still work.

## Technologies Used

- Python 3.11+
- OpenAlex API
- pandas
- requests
- SQLite
- SQL
- pytest, ruff and GitHub Actions for testing and CI

## How to Run the Project

### 1. Clone the repository

```bash
git clone https://github.com/Kartikeya9370/openalex-research-papers-etl.git
cd openalex-research-papers-etl
```

### 2. Install the dependencies

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt
```

### 3. Run the pipeline

```bash
python research_papers_etl.py --database my_papers.db
```

Without `--database`, the run upserts into the committed sample `research_papers_etl.db`. Passing a new path keeps the sample unchanged.

The script prints a preview of the loaded rows, the SQL validation summary, papers per year, and the five most cited papers.

### Command-line options

| Option | Default | Description |
|---|---|---|
| `--search-topic` | `renewable energy` | OpenAlex full-text search query |
| `--start-year` | `2024` | First publication year (inclusive) |
| `--end-year` | `2026` | Last publication year (inclusive); must not be before `--start-year` |
| `--per-page` | `50` | Number of papers requested, 1 to 200 (OpenAlex page limit) |
| `--database` | `research_papers_etl.db` | SQLite output path |

Example: `python research_papers_etl.py --search-topic "solar power" --start-year 2023 --end-year 2024 --per-page 100 --database solar.db`

An OpenAlex API key is optional. If the `OPENALEX_API_KEY` environment variable is set, it is sent as the `api_key` request parameter; the script's log messages never include request URLs or the key.

Exit codes: `0` on success, `1` if any stage fails, `2` for invalid command-line options.

## Testing and CI

```bash
pip install -r requirements-dev.txt
ruff format --check .
ruff check .
pytest
```

The tests run offline. They use a small synthetic OpenAlex response (`tests/fixtures/openalex_works_sample.json`) and temporary SQLite files, and cover extraction retries, transformation, quality checks, cleaning, idempotent loading, the command-line options, and a full `main()` run. GitHub Actions runs the same checks on every push to `main` and on pull requests, with tests on Python 3.11 to 3.14.

## Logging and request retries

The ETL emits timestamped, key-value log events for extraction, transformation, cleaning, loading, validation, and completion. Connection errors, timeouts, HTTP 429, and selected 5xx responses are retried up to three times with bounded exponential backoff; numeric `Retry-After` values are honored. Other HTTP errors fail immediately. A failure summary names the stage and error type, and the script exits with status 1 when a stage fails.

## Data quality checks

Before cleaning, the ETL checks for missing OpenAlex work IDs, duplicate IDs, missing or invalid publication dates, a mismatch between the API result count and transformed row count, and an empty result set. Failures are reported with actionable counts and stop the run before SQLite loading.

## Limitations and next steps

- **One page per run.** The script makes a single request (at most 200 papers). Cursor pagination would allow a full corpus.
- **Search results, not a census.** OpenAlex returns the most relevant matches for a free-text query, so the dataset is a sample of the topic.
- **Flat schema.** Authors and institutions are summarized as counts. Separate paper, author and institution tables would support richer SQL analysis.
- **Report vs. current code.** The report describes the first version, which replaced the table with `df.to_sql(if_exists="replace")`, and states a 2024-2025 year filter. The current script upserts by `paper_id`, and its default filter is 2024-2026.
