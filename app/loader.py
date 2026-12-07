"""Dataset loader, normalizer, and profiler for Movie Buddy (Phase 1)."""

from __future__ import annotations

import json
import logging
from datetime import date, datetime
from pathlib import Path
from typing import Any

import pandas as pd

logger = logging.getLogger(__name__)

DEFAULT_XLSX_PATH = Path("data/movie_buddy_starter_3000.xlsx")
DEFAULT_PROCESSED_DIR = Path("data/processed")

LANGUAGE_MAP: dict[str, str] = {
    "en": "English",
    "eng": "English",
    "english": "English",
    "hi": "Hindi",
    "hin": "Hindi",
    "hindi": "Hindi",
    "kn": "Kannada",
    "kan": "Kannada",
    "kannada": "Kannada",
    "ta": "Tamil",
    "tam": "Tamil",
    "tamil": "Tamil",
    "te": "Telugu",
    "tel": "Telugu",
    "telugu": "Telugu",
    "ml": "Malayalam",
    "mal": "Malayalam",
    "malayalam": "Malayalam",
    "ko": "Korean",
    "kor": "Korean",
    "korean": "Korean",
    "ja": "Japanese",
    "jp": "Japanese",
    "jpn": "Japanese",
    "japanese": "Japanese",
    "es": "Spanish",
    "spa": "Spanish",
    "spanish": "Spanish",
    "fr": "French",
    "fre": "French",
    "fra": "French",
    "french": "French",
}

TYPE_MAP: dict[str, str] = {
    "movie": "movie",
    "film": "movie",
    "series": "series",
    "tv": "series",
    "tv show": "series",
    "web series": "series",
}

ACCESS_TYPE_MAP: dict[str, str] = {
    "subscription": "subscription",
    "flatrate": "subscription",
    "free": "free",
    "free with ads": "free",
    "ads": "free",
    "rent": "rent",
    "buy": "buy",
}

MULTI_VALUE_COLUMNS = (
    "genres",
    "keywords",
    "mood",
    "themes",
    "watch_with",
    "content_notes",
    "streaming_in",
    "top_cast",
    "origin_country",
)


def _is_missing(val: Any) -> bool:
    if val is None:
        return True
    if isinstance(val, float) and pd.isna(val):
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def normalize_language(value: Any) -> str:
    """Canonicalize language variants (e.g. 'kannada', 'KN' -> 'Kannada')."""
    if _is_missing(value):
        return "unknown"
    raw = str(value).strip()
    key = raw.lower()
    if key in LANGUAGE_MAP:
        return LANGUAGE_MAP[key]
    return raw.title()


def normalize_type(value: Any) -> str:
    """Normalize title type to 'movie', 'series', or 'unknown'."""
    if _is_missing(value):
        return "unknown"
    key = str(value).strip().lower()
    return TYPE_MAP.get(key, "unknown")


def normalize_access_type(value: Any) -> tuple[str, str]:
    """Normalize access_type to ('subscription'|'free'|'rent'|'buy'|'unknown', raw_label)."""
    if _is_missing(value):
        return "unknown", "unknown"
    raw = str(value).strip()
    normalized = ACCESS_TYPE_MAP.get(raw.lower(), "unknown")
    return normalized, raw


def parse_multi_value(value: Any) -> list[str]:
    """Parse comma-separated values into a clean deduplicated list."""
    if _is_missing(value):
        return []
    if isinstance(value, list):
        items = [str(x).strip() for x in value if not _is_missing(x)]
    else:
        items = [part.strip() for part in str(value).split(",") if part.strip()]
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        lowered = item.lower()
        if lowered not in seen:
            seen.add(lowered)
            result.append(item)
    return result


def normalize_iso_date(value: Any) -> str:
    """Parse date-like value into ISO YYYY-MM-DD, or 'unknown' if invalid."""
    if _is_missing(value):
        return "unknown"
    if isinstance(value, (datetime, date)):
        return value.strftime("%Y-%m-%d")
    try:
        parsed = pd.to_datetime(str(value).strip(), errors="raise")
        return parsed.strftime("%Y-%m-%d")
    except Exception:
        return "unknown"


def compute_is_stale(checked_date: str, reference_date: date | None = None) -> bool:
    """Return True if checked_date is older than 30 days relative to reference_date (R6)."""
    if checked_date == "unknown":
        return True
    ref = reference_date or date.today()
    try:
        dt = datetime.strptime(checked_date, "%Y-%m-%d").date()
    except ValueError:
        return True
    return (ref - dt).days > 30


def _normalize_int_or_unknown(value: Any, min_val: int = 1) -> int | str:
    if _is_missing(value):
        return "unknown"
    try:
        num = int(round(float(value)))
        return num if num >= min_val else "unknown"
    except (TypeError, ValueError):
        return "unknown"


def _normalize_float_or_unknown(value: Any) -> float | str:
    if _is_missing(value):
        return "unknown"
    try:
        num = float(value)
        return round(num, 2)
    except (TypeError, ValueError):
        return "unknown"


def _clean_text_or_unknown(value: Any) -> str:
    if _is_missing(value):
        return "unknown"
    return str(value).strip()


def load_all_sheets(xlsx_path: Path | str = DEFAULT_XLSX_PATH) -> dict[str, pd.DataFrame]:
    """Load all sheets from the Excel workbook without modifying the source file."""
    path = Path(xlsx_path)
    if not path.exists():
        raise FileNotFoundError(f"Dataset file not found: {path}")
    xlsx = pd.ExcelFile(path, engine="openpyxl")
    return {name: xlsx.parse(name) for name in xlsx.sheet_names}


def clean_titles(df: pd.DataFrame) -> list[dict[str, Any]]:
    """Normalize Titles rows per the Data Dictionary and architecture rules."""
    records: list[dict[str, Any]] = []
    seen_ids: set[str] = set()

    for idx, row in df.iterrows():
        raw_id = row.get("title_id")
        if _is_missing(raw_id):
            title_id = f"auto_{idx}"
            logger.warning("Row %s missing title_id; assigned %s", idx, title_id)
        else:
            title_id = str(raw_id).strip()

        if title_id in seen_ids:
            logger.warning("Duplicate title_id %s at row %s; skipping duplicate", title_id, idx)
            continue
        seen_ids.add(title_id)

        title = _clean_text_or_unknown(row.get("title"))
        if title == "unknown":
            logger.warning("title_id=%s missing title", title_id)

        title_type = normalize_type(row.get("type"))
        language = normalize_language(row.get("language"))
        cert = _clean_text_or_unknown(row.get("certification_in"))
        if cert == "unknown":
            cert = "Unknown"

        runtime_min = _normalize_int_or_unknown(row.get("runtime_min"), min_val=1)
        seasons = (
            _normalize_int_or_unknown(row.get("seasons"), min_val=1)
            if title_type == "series"
            else None
        )
        episodes = (
            _normalize_int_or_unknown(row.get("episodes"), min_val=1)
            if title_type == "series"
            else None
        )
        binge_hours = (
            _normalize_float_or_unknown(row.get("binge_hours"))
            if title_type == "series"
            else None
        )
        status = (
            _clean_text_or_unknown(row.get("status"))
            if title_type == "series"
            else None
        )

        record: dict[str, Any] = {
            "title_id": title_id,
            "type": title_type,
            "title": title,
            "original_title": _clean_text_or_unknown(row.get("original_title")),
            "language": language,
            "dubbed_languages": [],
            "industry": _clean_text_or_unknown(row.get("industry")),
            "origin_country": parse_multi_value(row.get("origin_country")),
            "release_year": _normalize_int_or_unknown(row.get("release_year"), min_val=1880),
            "era": _clean_text_or_unknown(row.get("era")),
            "runtime_min": runtime_min,
            "length_bucket": _clean_text_or_unknown(row.get("length_bucket")),
            "seasons": seasons,
            "episodes": episodes,
            "binge_hours": binge_hours,
            "status": status,
            "certification_in": cert,
            "genres": parse_multi_value(row.get("genres")),
            "keywords": parse_multi_value(row.get("keywords")),
            "mood": parse_multi_value(row.get("mood")),
            "themes": parse_multi_value(row.get("themes")),
            "intensity": _clean_text_or_unknown(row.get("intensity")),
            "watch_with": parse_multi_value(row.get("watch_with")),
            "content_notes": parse_multi_value(row.get("content_notes")),
            "hook": _clean_text_or_unknown(row.get("hook")),
            "overview": _clean_text_or_unknown(row.get("overview")),
            "director_or_creator": _clean_text_or_unknown(row.get("director_or_creator")),
            "top_cast": parse_multi_value(row.get("top_cast")),
            "rating": _normalize_float_or_unknown(row.get("rating")),
            "rating_scale": "10-point (TMDB)",
            "vote_count": _normalize_int_or_unknown(row.get("vote_count"), min_val=0),
            "popularity": _normalize_float_or_unknown(row.get("popularity")),
            "streaming_in": parse_multi_value(row.get("streaming_in")),
            "free_to_watch": bool(row.get("free_to_watch")) if not _is_missing(row.get("free_to_watch")) else False,
            "watch_page_url": _clean_text_or_unknown(row.get("watch_page_url")),
            "poster_url": _clean_text_or_unknown(row.get("poster_url")),
            "tmdb_url": _clean_text_or_unknown(row.get("tmdb_url")),
            "imdb_url": _clean_text_or_unknown(row.get("imdb_url")),
            "has_plot": bool(row.get("has_plot")) if not _is_missing(row.get("has_plot")) else False,
            "search_text": _clean_text_or_unknown(row.get("search_text")),
            "data_as_of": normalize_iso_date(row.get("data_as_of")),
            "availability": [],
        }
        records.append(record)

    return records


def clean_where_to_watch(
    df: pd.DataFrame, reference_date: date | None = None
) -> list[dict[str, Any]]:
    """Filter availability to India only (R5) and normalize access_type and staleness (R6)."""
    rows: list[dict[str, Any]] = []
    for idx, row in df.iterrows():
        region = _clean_text_or_unknown(row.get("region")).upper()
        if region != "IN":
            continue

        title_id = _clean_text_or_unknown(row.get("title_id"))
        if title_id == "unknown":
            logger.warning("Where-to-watch row %s missing title_id; skipping", idx)
            continue

        access_type, access_type_raw = normalize_access_type(row.get("access_type"))
        checked_date = normalize_iso_date(row.get("as_of"))
        is_stale = compute_is_stale(checked_date, reference_date=reference_date)

        rows.append(
            {
                "title_id": title_id,
                "title": _clean_text_or_unknown(row.get("title")),
                "platform": _clean_text_or_unknown(row.get("platform")),
                "platform_group": _clean_text_or_unknown(row.get("platform_group")),
                "access_type": access_type,
                "access_type_raw": access_type_raw,
                "region": "IN",
                "checked_date": checked_date,
                "is_stale": is_stale,
            }
        )
    return rows


def build_and_save_processed(
    xlsx_path: Path | str = DEFAULT_XLSX_PATH,
    processed_dir: Path | str = DEFAULT_PROCESSED_DIR,
    reference_date: date | None = None,
) -> dict[str, Any]:
    """Load all sheets, clean per Data Dictionary, join availability, and save to data/processed."""
    sheets = load_all_sheets(xlsx_path)
    titles = clean_titles(sheets["Titles"])
    where_rows = clean_where_to_watch(sheets["Where to watch"], reference_date=reference_date)

    by_id = {item["title_id"]: item for item in titles}
    for avail in where_rows:
        target = by_id.get(avail["title_id"])
        if target is not None:
            target["availability"].append(
                {
                    "platform": avail["platform"],
                    "platform_group": avail["platform_group"],
                    "access_type": avail["access_type"],
                    "access_type_raw": avail["access_type_raw"],
                    "region": avail["region"],
                    "checked_date": avail["checked_date"],
                    "is_stale": avail["is_stale"],
                }
            )

    out_dir = Path(processed_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    # Save tabular CSVs for each cleaned sheet
    titles_flat = []
    for item in titles:
        flat = dict(item)
        for col in MULTI_VALUE_COLUMNS:
            flat[col] = ", ".join(flat[col])
        flat["dubbed_languages"] = ", ".join(flat["dubbed_languages"])
        flat["india_availability_count"] = len(flat.pop("availability"))
        titles_flat.append(flat)

    pd.DataFrame(titles_flat).to_csv(out_dir / "titles_cleaned.csv", index=False)
    pd.DataFrame(where_rows).to_csv(out_dir / "where_to_watch_cleaned.csv", index=False)

    if "Data dictionary" in sheets:
        sheets["Data dictionary"].to_csv(out_dir / "data_dictionary.csv", index=False)
    if "Sources and credits" in sheets:
        sheets["Sources and credits"].to_csv(out_dir / "sources_and_credits.csv", index=False)

    with (out_dir / "catalog.json").open("w", encoding="utf-8") as fh:
        json.dump(titles, fh, ensure_ascii=False, indent=2)

    return {
        "titles_count": len(titles),
        "where_to_watch_count": len(where_rows),
        "data_dictionary_count": len(sheets.get("Data dictionary", [])),
        "sources_count": len(sheets.get("Sources and credits", [])),
        "titles": titles,
        "where_to_watch": where_rows,
        "sheets": sheets,
    }


def generate_dataset_profile(
    result: dict[str, Any],
    output_path: Path | str = Path("docs/dataset_profile.md"),
) -> Path:
    """Write dataset profiling summary (schema, null rates, distinct values, 5 sample rows)."""
    from collections import Counter

    sheets = result["sheets"]
    t_raw = sheets["Titles"]
    w_raw = sheets["Where to watch"]

    lines = [
        "# Movie Buddy — Dataset Profile",
        "",
        "> Generated from `data/movie_buddy_starter_3000.xlsx` without modifying the source file.",
        "",
        "## Sheet Row Counts",
        f"- **Titles:** {len(t_raw)} rows, {len(t_raw.columns)} columns",
        f"- **Where to watch:** {len(w_raw)} rows, {len(w_raw.columns)} columns (all India `IN`)",
        f"- **Data dictionary:** {len(sheets.get('Data dictionary', []))} rows",
        f"- **Sources and credits:** {len(sheets.get('Sources and credits', []))} rows",
        "",
        "## Distinct Values (Normalized)",
        "",
        "### `type`",
    ]

    for key, count in Counter(item["type"] for item in result["titles"]).most_common():
        lines.append(f"- `{key}`: {count}")

    lines += ["", "### `language`"]
    for key, count in Counter(item["language"] for item in result["titles"]).most_common():
        lines.append(f"- `{key}`: {count}")

    lines += ["", "### `access_type` (Where to watch)"]
    for key, count in Counter(item["access_type"] for item in result["where_to_watch"]).most_common():
        lines.append(f"- `{key}`: {count}")

    lines += ["", "## Null Rates (`Titles`)", "", "| Column | Null Count | Null % |", "|---|---|---|"]
    for col in t_raw.columns:
        null_count = int(t_raw[col].isna().sum())
        pct = round(100.0 * null_count / len(t_raw), 2) if len(t_raw) else 0.0
        lines.append(f"| `{col}` | {null_count} | {pct}% |")

    lines += ["", "## 5 Sample Cleaned Titles", ""]
    for item in result["titles"][:5]:
        avail = ", ".join(
            f"{a['platform']} ({a['access_type_raw']})" for a in item["availability"][:3]
        ) or "None"
        lines.append(
            f"- **{item['title_id']}** | `{item['type']}` | **{item['title']}** "
            f"({item['release_year']}, {item['language']}) | runtime={item['runtime_min']} | "
            f"rating={item['rating']} | genres={item['genres']} | India: {avail}"
        )

    out_path = Path(output_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


if __name__ == "__main__":
    res = build_and_save_processed()
    profile_path = generate_dataset_profile(res)
    print(f"Saved processed data to {DEFAULT_PROCESSED_DIR} and profile to {profile_path}")
    print(f"Titles: {res['titles_count']}, Where to watch (IN): {res['where_to_watch_count']}")
    for sample in res["titles"][:5]:
        print(
            {
                "title_id": sample["title_id"],
                "type": sample["type"],
                "title": sample["title"],
                "language": sample["language"],
                "release_year": sample["release_year"],
                "runtime_min": sample["runtime_min"],
                "seasons": sample["seasons"],
                "rating": sample["rating"],
                "certification_in": sample["certification_in"],
                "genres": sample["genres"],
                "india_platforms": len(sample["availability"]),
            }
        )
