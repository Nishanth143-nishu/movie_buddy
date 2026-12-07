# Movie Buddy — Problem Statement & Project Context

> [!NOTE]
> This document synthesizes the full project specification from [problemStatement.txt](file:///c:/Users/Nishanth/Desktop/movie%20buddy/docs/problemStatement.txt).
> **Data Dictionary Status:** Pending — [movie_buddy_starter_3000.xlsx](file:///c:/Users/Nishanth/Desktop/movie%20buddy/data/movie_buddy_starter_3000.xlsx) is currently corrupted (its binary ZIP/Deflate streams contain UTF-8 `U+FFFD` replacement bytes), so the Data Dictionary sheet could not be read yet.

---

## 1. Role & Execution Workflow

Act as a senior full-stack engineer building a complete, runnable application called **Movie Buddy** in this workspace.

Follow this execution order:
1. Inspect the dataset and save a summary to `docs/dataset_profile.md`.
2. Write a short implementation plan.
3. Implement the application.
4. Run and test the application.
5. Fix any bugs.
6. Write `README.md` (documenting any assumptions made rather than asking unnecessary questions).

---

## 2. Product Goal

**Movie Buddy** recommends movies and series by **"vibe"** and tells users where to **LEGALLY** watch them in **India**.

- **Example user input:** `"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"`
- **Output:** Up to **5** titles, chosen **only** from the provided dataset (~3,000 titles across Indian and international languages, including Kannada, Hindi, Tamil, Telugu, and Malayalam).

---

## 3. Hard Rules (Non-Negotiable)

| ID | Rule |
|---|---|
| **R1** | Every recommended title **must** exist in the dataset. Never invent or recall a title from model memory. Enforce in code by validating every returned title ID against the dataset after any LLM step and dropping non-matches. |
| **R2** | All displayed facts (year, language, runtime, seasons, rating, platforms, access type, checked date) **must** come from dataset fields, never from LLM memory. |
| **R3** | Maximum **5** results. Fewer is fine; zero is fine if nothing matches. |
| **R4** | **Only legal sources.** Show only platforms present in the dataset's availability data. Never link to or mention piracy sites, torrents, or "free download" sites. |
| **R5** | **India-specific availability.** If the dataset includes other regions, use only India rows. |
| **R6** | Every availability entry must display the date it was last checked. If older than **30 days**, show a `"may be outdated"` note. |
| **R7** | Hard constraints (language, runtime, movie vs. series, access type such as `free`) are **filters**, not suggestions. Never return a title that violates them. Vibe/theme is the soft part handled by ranking. |
| **R8** | If no title satisfies all hard constraints, state so plainly, then offer closest matches with a clear label explaining **which** constraint was relaxed (e.g., `"Runtime is 2h 10m, slightly over your 2h limit"`). Never silently relax a constraint. |
| **R9** | No hallucinated "why it matches" text: explanations must reference real dataset fields (genre, tags, synopsis, themes) of that title. |

---

## 4. Dataset Handling

- **Source:** [movie_buddy_starter_3000.xlsx](file:///c:/Users/Nishanth/Desktop/movie%20buddy/data/movie_buddy_starter_3000.xlsx) (do not modify the original file). If multiple sheets/files exist, use the one with ~3,000 title rows and treat others (e.g., availability) as joinable tables.
- **Initial Profiling:** Write a script that prints schema, row count, null rates, distinct values for `language`, `type`, and `access type`, plus 5 sample rows. Save a short summary to `docs/dataset_profile.md`.
- **Normalisation on Load (in memory, without altering the source file):**
  - `language` names: e.g., `"Kannada"`, `"kannada"`, `"KN"` → `"Kannada"`.
  - `type`: `"movie"` or `"series"`.
  - `runtime`: integer minutes (for series, keep `seasons` and optionally episode runtime).
  - `access type`: one of `"subscription"`, `"free"`, `"rent"`, `"buy"`.
  - `rating`: float (track scale, e.g., IMDb 10-point).
  - `dates`: ISO format (`YYYY-MM-DD`).
  - Multi-valued fields (`genres`, `languages`, `platforms`): lists.
- **Multi-platform & Multi-language Handling:**
  - Preserve all platform/access-type combinations per title (e.g., free with ads on one platform, rent on another).
  - Match requested language against original language first, then available audio/dubbed languages (if present), and indicate which matched.
- **Missing Data & IDs:**
  - Log—do not crash on—rows with missing critical fields. Treat missing values as `"unknown"` and never guess. A title with unknown runtime cannot satisfy a runtime filter.
  - Generate a stable internal ID for each title if one does not exist.

> [!WARNING]
> **Data Dictionary Placeholder:** Once an uncorrupted copy of `data/movie_buddy_starter_3000.xlsx` (or an exported Data Dictionary CSV) is provided, inspect its sheets and append the exact column definitions, types, and value domains here.

---

## 5. Query Understanding

Convert free-text user input into a structured query:

```json
{
  "vibe_text": "light, friendship",
  "moods": ["light", "feel-good"],
  "themes": ["friendship"],
  "languages": ["Kannada", "Hindi"],
  "type": null,
  "max_runtime_min": 120,
  "min_runtime_min": null,
  "max_seasons": null,
  "access_types": ["free"],
  "platforms": [],
  "min_rating": null,
  "year_from": null,
  "year_to": null,
  "exclude_genres": [],
  "ambiguities": []
}
```

- **Dual Parser:** Use an LLM call with JSON output if an API key is configured, **and** implement a rule-based fallback parser (regex + keyword maps) so the app works fully with no API key.
- **Supported Phrases:** `"under 2 hours"`, `"less than 90 mins"`, `"short"`, `"binge-worthy"`, `"one season"`, `"free"`, `"on Netflix"`, `"no horror"`, `"old classics"`, `"after 2015"`, `"either Kannada or Hindi"`, `"not Hindi"`.
- **"Free to watch" Semantics:** Means `access_type = "free"` only. Do **not** treat `"subscription"` as free (document this distinction in `README.md`).
- **Edge Cases:**
  - **Vague queries** (e.g., `"something good"`): still return results ranked by rating and popularity, plus a hint inviting the user to add mood, language, or runtime.
  - **Off-topic queries** (not about movies/series): reply politely that Movie Buddy only provides movie and series recommendations.

---

## 6. Retrieval & Ranking Pipeline

1. **Step A — Hard Filter:** Filter the dataset using the structured query (`language`, `type`, `runtime`, `seasons`, `access_type`, `year`, `exclude_genres`, `platform`, `min_rating`) and India-only availability.
2. **Step B — Soft Vibe Ranking:**
   - Build a text document per title (`genres + tags + themes + synopsis + mood keywords`).
   - Score with local embeddings (`sentence-transformers`, no paid API) if available, with **TF-IDF / BM25** as fallback.
   - Add a small boost for rating and for matching multiple requested themes.
   - Apply a light diversity step so the 5 picks are not near-duplicates (e.g., same franchise) and, when multiple languages are requested, include a spread if quality allows.
3. **Step C — Top 5:** Select up to 5 titles.
4. **Step D — Explanations (`hook` and `why it matches`):**
   - Preferred: LLM writes both using **only** the dataset record for that title and the user's query.
   - Fallback (no API key): template-based text from dataset fields (one-line hook from the synopsis's first sentence or existing tagline, trimmed; why-it-matches citing matched tags, language, and runtime).
5. **Step E — Validate & Render:** Validate final output against the dataset (**R1** and **R2**) before returning.

---

## 7. Output Format & API

Each of the (up to 5) recommendation cards must include:
1. Title
2. Type badge (`"Movie"` or `"Series"`)
3. Year
4. Language (with a note if matched via dubbed audio)
5. Runtime (`"1h 45m"` for movies; `"N seasons"` plus episode count/runtime if available for series)
6. Rating (with source, e.g., `"IMDb 7.8/10"`)
7. One-line hook
8. Why it matches (1–2 sentences tied to the user's request and dataset fields)
9. Where to watch (India): rows with platform name, access type badge (`Subscription` / `Free` / `Rent` / `Buy`), price if available (for rent/buy), and `"Checked on: DD Mon YYYY"`. Platforms matching the user's requested access type appear first; entries older than 30 days show `"may be outdated"`.
10. Fallback when no India availability rows exist: display `"Streaming availability not found in dataset"`.

Also include a short intro line above the cards restating what was understood (e.g., `"Light friendship picks in Kannada or Hindi, under 2h, free to watch"`), and expose the same structured data as clean JSON from the API.

---

## 8. UI Requirements

- Single-page, mobile-friendly, clean, modern web UI.
- Chat-style input box at the bottom with a send button, plus 4–5 clickable example prompts:
  - `"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"`
  - `"Edge-of-the-seat Malayalam thriller, any platform"`
  - `"Feel-good Tamil series, 1 season, subscription is fine"`
  - `"Comfort watch for a rainy day, Telugu, under 2.5 hours"`
  - `"Mind-bending international sci-fi, rent or buy is ok"`
- Optional editable filter chips (language, movie/series, runtime, access type) that re-run search when modified/removed.
- Loading, empty, and friendly error states.
- Session state for follow-ups (e.g., `"something shorter"`, `"same but in Tamil"`).
- Accessible (keyboard navigable, sufficient contrast, alt text for any posters; do not hotlink posters unless URLs exist in the dataset—use clean text-only cards otherwise).
- No login, payments, or tracking.

---

## 9. Tech Stack & Layout

- **Backend:** Python 3.11+, FastAPI, pandas, scikit-learn (TF-IDF), optional `sentence-transformers`.
- **Frontend:** Single HTML page with vanilla JS or lightweight React via Vite, served from the same server (`uvicorn app.main:app --reload`).
- **LLM (Optional):** Read `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` from env or `.env` (never commit keys). Must work fully without any key.
- **Endpoints:**
  - `POST /api/recommend` — `{ "query": str, "session_id": str? }` → `{ parsed_query, results[], notes[] }`
  - `GET /api/health`
  - `GET /api/meta` — available languages, platforms, counts

**Suggested Folder Layout:**
```text
movie-buddy/
  data/                 # provided dataset, untouched
  app/
    main.py
    loader.py           # load + normalise dataset
    query_parser.py     # LLM parser + rule-based fallback
    filters.py          # hard constraints
    ranker.py           # vibe scoring + diversity
    explain.py          # hook + why text (LLM or template)
    validate.py         # guardrails for R1/R2
    schemas.py
  web/                  # frontend
  tests/
  docs/dataset_profile.md
  README.md
  requirements.txt
  .env.example
```

---

## 10. Tests & Acceptance Criteria

Automated `pytest` suite covering **T1–T10**:
- **T1:** Example query (`"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"`) returns ≤ 5 results, all in dataset, Kannada/Hindi (or clearly labelled dubbed), runtime ≤ 120 min, ≥ 1 India availability row with `free`.
- **T2:** Deliberately impossible query (e.g., `"Kannada documentary series under 20 minutes, free"`) returns honest `"no exact match"` message + clearly labelled near-matches or empty list; no invented titles.
- **T3:** Validator test: injecting a fake title into LLM/explainer output strips it.
- **T4:** Series query shows `"N seasons"` (not runtime); movie query shows runtime (not seasons).
- **T5:** Stale availability (> 30 days) shows `"may be outdated"` tag.
- **T6:** Works with no API key at all (fallback parser + template text).
- **T7:** Language normalisation: `"kannada"`, `"Kannada"`, `"KN"` all work.
- **T8:** `"Not Hindi"` and `"no horror"` exclusions are respected.
- **T9:** Never more than 5 results.
- **T10:** Titles with missing runtime are excluded when a runtime filter is applied and never displayed with a made-up runtime.

Additionally, run the app against at least **10 varied queries** (Tamil, Telugu, Malayalam, international, series, rent/buy, and vague) and save a short report to `docs/test_report.md`.

---

## 11. README & Definition of Done

`README.md` must cover: 3–4 line overview, copy-paste setup/run commands, dataset usage & normalisation rules, hard filters vs. vibe ranking, `"only from dataset"` enforcement, availability `"checked date"` & staleness rule, definition of `"free"`, known limitations/assumptions, and example queries with sample output.

**Definition of Done:**
- App starts with one command and UI loads.
- Section 1 example query works end-to-end.
- All tests in Section 10 pass.
- No title, fact, or platform ever appears that is not in the dataset.
- `README.md` and `docs/` are complete.
