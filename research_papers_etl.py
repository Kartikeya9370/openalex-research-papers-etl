import argparse
import logging
import os
import sqlite3
import time
from contextlib import closing

import pandas as pd
import requests

API_URL = "https://api.openalex.org/works"
DB_NAME = "research_papers_etl.db"
TABLE_NAME = "research_papers"

SEARCH_TOPIC = "renewable energy"
START_YEAR = 2024
END_YEAR = 2026
PER_PAGE = 50
MAX_PER_PAGE = 200  # OpenAlex page-size limit


OPENALEX_API_KEY = os.getenv("OPENALEX_API_KEY")

MAX_RETRIES = 3
BACKOFF_FACTOR_SECONDS = 1.0
MAX_BACKOFF_SECONDS = 30.0
REQUEST_TIMEOUT_SECONDS = 30
RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


def _retry_delay(attempt, response=None):
    """Return a bounded exponential delay, honoring a numeric Retry-After header when present."""
    if response is not None:
        retry_after = response.headers.get("Retry-After")
        if retry_after:
            try:
                return min(max(float(retry_after), 0.0), MAX_BACKOFF_SECONDS)
            except ValueError:
                pass
    return min(BACKOFF_FACTOR_SECONDS * (2**attempt), MAX_BACKOFF_SECONDS)


def extract_papers():
    params = {
        "search": SEARCH_TOPIC,
        "filter": f"publication_year:{START_YEAR}-{END_YEAR},type:article",
        "per_page": PER_PAGE,
    }

    if OPENALEX_API_KEY:
        params["api_key"] = OPENALEX_API_KEY

    for attempt in range(MAX_RETRIES + 1):
        try:
            response = requests.get(API_URL, params=params, timeout=REQUEST_TIMEOUT_SECONDS)
        except requests.exceptions.SSLError:
            raise
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout) as error:
            if attempt >= MAX_RETRIES:
                raise
            delay = _retry_delay(attempt)
            logger.warning(
                "event=openalex_retry reason=%s attempt=%s retries_remaining=%s wait_seconds=%.1f",
                type(error).__name__,
                attempt + 1,
                MAX_RETRIES - attempt,
                delay,
            )
            time.sleep(delay)
            continue

        if response.status_code in RETRYABLE_STATUS_CODES:
            if attempt >= MAX_RETRIES:
                response.raise_for_status()
            delay = _retry_delay(attempt, response)
            logger.warning(
                "event=openalex_retry status_code=%s attempt=%s retries_remaining=%s wait_seconds=%.1f",
                response.status_code,
                attempt + 1,
                MAX_RETRIES - attempt,
                delay,
            )
            time.sleep(delay)
            continue

        response.raise_for_status()
        payload = response.json()
        results = payload.get("results")
        if not isinstance(results, list):
            raise ValueError("OpenAlex response is missing a results list")

        logger.info("event=openalex_extracted records=%s", len(results))
        return payload

    raise RuntimeError("OpenAlex request ended without a response")


PAPER_COLUMNS = [
    "paper_id",
    "title",
    "publication_year",
    "publication_date",
    "cited_by_count",
    "is_open_access",
    "oa_status",
    "journal_name",
    "first_author",
    "author_count",
    "institutions_count",
    "language",
    "doi",
    "paper_url",
    "search_topic",
]


def transform_to_dataframe(data):
    results = data.get("results", [])
    rows = []

    for work in results:
        # OpenAlex returns explicit nulls (not just missing keys) for some nested
        # objects, e.g. "primary_location": null, so normalise them with `or`.
        authorships = work.get("authorships") or []
        open_access = work.get("open_access") or {}
        primary_location = work.get("primary_location") or {}
        source = primary_location.get("source") or {}

        # First author name
        first_author = None
        if authorships:
            first_author = (authorships[0].get("author") or {}).get("display_name")

        # Count unique institutions appearing across authorships
        institution_ids = set()
        for authorship in authorships:
            institutions = authorship.get("institutions") or []
            for institution in institutions:
                inst_id = (institution or {}).get("id")
                if inst_id:
                    institution_ids.add(inst_id)

        row = {
            "paper_id": work.get("id"),
            "title": work.get("display_name"),
            "publication_year": work.get("publication_year"),
            "publication_date": work.get("publication_date"),
            "cited_by_count": work.get("cited_by_count"),
            "is_open_access": open_access.get("is_oa"),
            "oa_status": open_access.get("oa_status"),
            "journal_name": source.get("display_name"),
            "first_author": first_author,
            "author_count": len(authorships),
            "institutions_count": len(institution_ids),
            "language": work.get("language"),
            "doi": work.get("doi"),
            "paper_url": primary_location.get("landing_page_url"),
            "search_topic": SEARCH_TOPIC,
        }

        rows.append(row)

    # Fixed columns keep the schema stable even when the API returns no results.
    df = pd.DataFrame(rows, columns=PAPER_COLUMNS)
    return df


def quality_check_papers(df, expected_rows=None):
    """Return actionable quality issues for paper identifiers, dates, duplicates, and row drift."""
    issues = []
    if df.empty:
        issues.append(
            "no papers to load: OpenAlex returned 0 results; widen --search-topic or the year range"
        )
    if "paper_id" not in df.columns:
        issues.append("missing required column 'paper_id'")
        missing_ids = len(df)
        duplicate_ids = 0
    else:
        missing_ids = int(df["paper_id"].isna().sum())
        duplicate_ids = int(df["paper_id"].dropna().duplicated().sum())
        if missing_ids:
            issues.append(f"{missing_ids} row(s) have no paper_id; check OpenAlex work IDs")
        if duplicate_ids:
            issues.append(
                f"{duplicate_ids} duplicate paper_id value(s); deduplicate the API results"
            )

    if "publication_date" not in df.columns:
        invalid_dates = len(df)
        issues.append("missing required column 'publication_date'")
    else:
        invalid_dates = int(pd.to_datetime(df["publication_date"], errors="coerce").isna().sum())
        if invalid_dates:
            issues.append(
                f"{invalid_dates} row(s) have missing or invalid publication_date; inspect source records"
            )

    if expected_rows is not None and len(df) != expected_rows:
        issues.append(
            f"row-count drift: expected {expected_rows} transformed row(s) from API results, got {len(df)}"
        )

    return {
        "ok": not issues,
        "row_count": len(df),
        "missing_ids": missing_ids,
        "duplicate_ids": duplicate_ids,
        "invalid_dates": invalid_dates,
        "issues": issues,
    }


def clean_papers_data(df):

    if df.empty:
        return df

    df["publication_date"] = pd.to_datetime(df["publication_date"], errors="coerce")

    numeric_cols = ["publication_year", "cited_by_count", "author_count", "institutions_count"]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")

    # astype(bool) keeps an INTEGER column in SQLite even when some flags were missing.
    df["is_open_access"] = df["is_open_access"].fillna(False).astype(bool)

    text_cols = [
        "title",
        "oa_status",
        "journal_name",
        "first_author",
        "language",
        "doi",
        "paper_url",
    ]
    for col in text_cols:
        df[col] = df[col].fillna("Unknown")

    df = df.dropna(subset=["paper_id", "publication_year"])

    df = df.drop_duplicates(subset=["paper_id"]).reset_index(drop=True)

    return df


def load_to_sqlite(df, db_name=DB_NAME, table_name=TABLE_NAME):
    """Create the target schema once, then upsert papers by their stable OpenAlex ID."""
    if not table_name.replace("_", "").isalnum():
        raise ValueError("table_name must contain only letters, numbers, and underscores")

    columns = list(df.columns)
    if "paper_id" not in columns:
        raise ValueError("Cannot load papers without a paper_id column")

    def quote(identifier):
        return '"' + identifier.replace('"', '""') + '"'

    def sql_type(series):
        if pd.api.types.is_bool_dtype(series) or pd.api.types.is_integer_dtype(series):
            return "INTEGER"
        if pd.api.types.is_float_dtype(series):
            return "REAL"
        return "TEXT"

    definitions = []
    for column in columns:
        constraint = " PRIMARY KEY NOT NULL" if column == "paper_id" else ""
        definitions.append(f"{quote(column)} {sql_type(df[column])}{constraint}")

    connection = sqlite3.connect(db_name)
    try:
        connection.execute(
            f"CREATE TABLE IF NOT EXISTS {quote(table_name)} ({', '.join(definitions)})"
        )
        # Tables written by the original df.to_sql(if_exists="replace") version have no
        # primary key, so ON CONFLICT(paper_id) would fail. Give them a unique index instead.
        primary_keys = [
            column_info[1]
            for column_info in connection.execute(f"PRAGMA table_info({quote(table_name)})")
            if column_info[5]
        ]
        if primary_keys != ["paper_id"]:
            connection.execute(
                f"CREATE UNIQUE INDEX IF NOT EXISTS {quote(table_name + '_paper_id_uidx')} "
                f"ON {quote(table_name)} ({quote('paper_id')})"
            )
        connection.execute(
            f"CREATE INDEX IF NOT EXISTS {quote(table_name + '_publication_year_idx')} "
            f"ON {quote(table_name)} ({quote('publication_year')})"
            if "publication_year" in columns
            else "SELECT 1"
        )

        if df.empty:
            connection.commit()
            return

        value_placeholders = ", ".join("?" for _ in columns)
        column_names = ", ".join(quote(column) for column in columns)
        updates = ", ".join(
            f"{quote(column)} = excluded.{quote(column)}"
            for column in columns
            if column != "paper_id"
        )
        conflict_action = f"DO UPDATE SET {updates}" if updates else "DO NOTHING"
        sql = (
            f"INSERT INTO {quote(table_name)} ({column_names}) VALUES ({value_placeholders}) "
            f"ON CONFLICT({quote('paper_id')}) {conflict_action}"
        )

        def normalize(value):
            if pd.isna(value):
                return None
            if isinstance(value, pd.Timestamp):
                # sqlite3 cannot bind pandas Timestamps; store the same text format
                # that earlier df.to_sql() loads produced (e.g. "2024-01-26 00:00:00").
                return value.strftime("%Y-%m-%d %H:%M:%S")
            return value.item() if hasattr(value, "item") else value

        rows = [
            tuple(normalize(value) for value in row)
            for row in df.itertuples(index=False, name=None)
        ]
        connection.executemany(sql, rows)
        connection.commit()
        logger.info("event=sqlite_upsert rows=%s table=%s", len(rows), table_name)
    finally:
        connection.close()


def read_from_sqlite(db_name=DB_NAME, table_name=TABLE_NAME):

    query = f"SELECT * FROM {table_name} LIMIT 10;"
    with closing(sqlite3.connect(db_name)) as connection:
        return pd.read_sql_query(query, connection)


def get_sql_summary(db_name=DB_NAME, table_name=TABLE_NAME):

    summary_query = f"""
    SELECT
        COUNT(*) AS total_papers,
        MIN(publication_year) AS earliest_year,
        MAX(publication_year) AS latest_year,
        AVG(cited_by_count) AS avg_citations,
        SUM(CASE WHEN is_open_access = 1 THEN 1 ELSE 0 END) AS open_access_papers
    FROM {table_name};
    """

    papers_per_year_query = f"""
    SELECT publication_year, COUNT(*) AS papers_count
    FROM {table_name}
    GROUP BY publication_year
    ORDER BY publication_year;
    """

    top_cited_query = f"""
    SELECT title, cited_by_count, journal_name
    FROM {table_name}
    ORDER BY cited_by_count DESC
    LIMIT 5;
    """

    with closing(sqlite3.connect(db_name)) as connection:
        summary_df = pd.read_sql_query(summary_query, connection)
        papers_per_year_df = pd.read_sql_query(papers_per_year_query, connection)
        top_cited_df = pd.read_sql_query(top_cited_query, connection)

    return summary_df, papers_per_year_df, top_cited_df


def _log_failure_summary(stage, error, counts):
    """Log a safe, machine-readable summary without echoing request URLs or API keys."""
    response = getattr(error, "response", None)
    status_code = getattr(response, "status_code", None)
    logger.error(
        "event=etl_failure_summary stage=%s error_type=%s status_code=%s raw_papers=%s transformed_rows=%s cleaned_rows=%s",
        stage,
        type(error).__name__,
        status_code,
        counts.get("raw_papers", 0),
        counts.get("transformed_rows", 0),
        counts.get("cleaned_rows", 0),
    )


def parse_args(argv=None):
    """Parse configurable extraction and database options while preserving project defaults."""
    parser = argparse.ArgumentParser(description="Extract OpenAlex papers into SQLite.")
    parser.add_argument(
        "--search-topic",
        default=SEARCH_TOPIC,
        help=f"OpenAlex search topic (default: {SEARCH_TOPIC})",
    )
    parser.add_argument(
        "--start-year",
        type=int,
        default=START_YEAR,
        help=f"First publication year (default: {START_YEAR})",
    )
    parser.add_argument(
        "--end-year",
        type=int,
        default=END_YEAR,
        help=f"Last publication year (default: {END_YEAR})",
    )
    parser.add_argument(
        "--per-page", type=int, default=PER_PAGE, help=f"OpenAlex page size (default: {PER_PAGE})"
    )
    parser.add_argument(
        "--database", default=DB_NAME, help=f"SQLite output path (default: {DB_NAME})"
    )
    args = parser.parse_args(argv)
    if args.start_year > args.end_year:
        parser.error("--start-year must be less than or equal to --end-year")
    if not 1 <= args.per_page <= MAX_PER_PAGE:
        parser.error(f"--per-page must be between 1 and {MAX_PER_PAGE} (OpenAlex limit)")
    return args


def main(args=None):
    """Run the ETL pipeline and return a nonzero exit code for any failed stage."""
    global SEARCH_TOPIC, START_YEAR, END_YEAR, PER_PAGE, DB_NAME
    args = args or parse_args([])
    SEARCH_TOPIC = args.search_topic
    START_YEAR = args.start_year
    END_YEAR = args.end_year
    PER_PAGE = args.per_page
    DB_NAME = args.database
    stage = "startup"
    counts = {
        "raw_papers": 0,
        "transformed_rows": 0,
        "cleaned_rows": 0,
    }
    logger.info(
        "event=etl_started topic=%s start_year=%s end_year=%s per_page=%s",
        SEARCH_TOPIC,
        START_YEAR,
        END_YEAR,
        PER_PAGE,
    )

    try:
        stage = "extract"
        raw_data = extract_papers()
        counts["raw_papers"] = len(raw_data["results"])

        stage = "transform"
        df = transform_to_dataframe(raw_data)
        counts["transformed_rows"] = len(df)
        logger.info("event=transform_complete rows=%s", counts["transformed_rows"])

        stage = "quality_check"
        quality = quality_check_papers(df, expected_rows=counts["raw_papers"])
        if not quality["ok"]:
            logger.error("event=data_quality_failed issues=%s", "; ".join(quality["issues"]))
            raise ValueError("; ".join(quality["issues"]))
        logger.info(
            "event=data_quality_passed rows=%s missing_ids=%s duplicates=%s invalid_dates=%s",
            quality["row_count"],
            quality["missing_ids"],
            quality["duplicate_ids"],
            quality["invalid_dates"],
        )

        stage = "clean"
        cleaned_df = clean_papers_data(df)
        counts["cleaned_rows"] = len(cleaned_df)
        logger.info("event=clean_complete rows=%s", counts["cleaned_rows"])

        stage = "load"
        load_to_sqlite(cleaned_df, DB_NAME)
        logger.info("event=load_complete database=%s table=%s", DB_NAME, TABLE_NAME)

        stage = "validate"
        preview_df = read_from_sqlite(DB_NAME)
        summary_df, papers_per_year_df, top_cited_df = get_sql_summary(DB_NAME)
        logger.info(
            "event=validation_complete rows=%s years=%s",
            counts["cleaned_rows"],
            len(papers_per_year_df),
        )

        print("\nPreview of data read from SQLite:")
        print(preview_df)
        print("\nSQL validation summary:")
        print(summary_df)
        print("\nPapers per year:")
        print(papers_per_year_df)
        print("\nTop 5 most cited papers:")
        print(top_cited_df)

        logger.info(
            "event=etl_complete status=success raw_papers=%s transformed_rows=%s cleaned_rows=%s",
            counts["raw_papers"],
            counts["transformed_rows"],
            counts["cleaned_rows"],
        )
        return 0
    except Exception as error:
        _log_failure_summary(stage, error, counts)
        return 1


if __name__ == "__main__":
    raise SystemExit(main(parse_args()))
