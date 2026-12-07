# Movie Buddy — Implementation Plan (Phases 0–9)

> Derived from [architecture.md](file:///c:/Users/Nishanth/Desktop/movie%20buddy/docs/architecture.md) and [problemStatement.md](file:///c:/Users/Nishanth/Desktop/movie%20buddy/docs/problemStatement.md).
> **Cost & Tooling Constraint:** Uses **100% free, open-source tools and free-tier APIs only** (Python 3.11+, FastAPI, `scikit-learn`, `sentence-transformers` / `fastembed`, local `faiss-cpu` or `chromadb`, Groq free tier with deterministic local fallbacks, `pytest`, and Render free tier).

---

## Phase 0 — Setup

- **Goal:** Initialize the repository structure, Python environment, dependency manifests, and configuration templates so all subsequent phases run reproducibly with one command.
- **Tasks:**
  1. Create the folder layout: `app/` (`__init__.py`, `main.py`, `loader.py`, `query_parser.py`, `filters.py`, `ranker.py`, `explain.py`, `validate.py`, `schemas.py`), `web/`, `tests/`, `docs/`, and `data/` (untouched).
  2. Create `requirements.txt` pinned to lightweight, free packages (`fastapi`, `uvicorn`, `pandas`, `openpyxl`, `scikit-learn`, `pydantic`, `python-dotenv`, `groq`, `pytest`, `httpx`, plus optional `sentence-transformers` / `faiss-cpu` or `chromadb`).
  3. Create `.env.example` with `GROQ_API_KEY=` (and optional `GROQ_MODEL=llama-3.1-8b-instant`) and ensure `.gitignore` excludes `.env`, `.venv/`, and vector cache artifacts if regenerated at build time.
  4. Verify local Python 3.11+ virtual environment setup and confirm `uvicorn app.main:app --reload` starts a minimal `/api/health` endpoint.
- **Exit Criteria:**
  - `GET /api/health` returns `200 OK` (`{"status": "ok"}`).
  - `.env.example` and `requirements.txt` are present; no secrets are committed.

---

## Phase 1 — Load and Clean the Data

- **Goal:** Profile the raw dataset, load all ~3,000 title and India availability records into a clean, normalized in-memory store without modifying `data/movie_buddy_starter_3000.xlsx`, and handle missing/stale fields safely.
- **Tasks:**
  1. *(Prerequisite)* Ensure `data/movie_buddy_starter_3000.xlsx` is a valid, uncorrupted `.xlsx` file (currently corrupted with `U+FFFD` replacement bytes).
  2. Write a profiling script to inspect schema, row count, null rates, distinct values (`language`, `type`, `access_type`), and 5 sample rows; save the output to `docs/dataset_profile.md`.
  3. Implement `app/loader.py`:
     - Assign a stable internal `title_id` if missing.
     - Normalize `language` (`"kannada"`, `"KN"` → `"Kannada"`), separating original language from dubbed/audio languages.
     - Normalize `type` → `"movie"` or `"series"`; `runtime` → integer minutes (keep `seasons` + optional episode runtime for series); `access_type` → `"subscription" | "free" | "rent" | "buy"`; `rating` → float (with scale); `checked_date` → ISO `YYYY-MM-DD`; multi-valued fields → lists.
     - Filter availability rows to **India only** (**R5**) and preserve all `(platform, access_type, price, checked_date)` combinations.
     - Compute `is_stale = (today - checked_date) > 30 days` (**R6**).
     - Log rows with missing critical fields without crashing; store missing values as `"unknown"` (never guess).
- **Exit Criteria:**
  - `docs/dataset_profile.md` is generated from the valid dataset.
  - `app/loader.py` loads ~3,000 titles cleanly with zero crashes on missing fields, India-only availability, normalized enums, and accurate `is_stale` flags.

---

## Phase 2 — Chunking (Vibe Document Construction)

- **Goal:** Build structured, information-dense text documents ("chunks") per title from verified dataset fields using a **1:1 Metadata-Enriched Vibe Document** strategy so semantic and lexical retrieval accurately captures mood, theme, and genre without exceeding embedding token limits.
- **Tasks:**
  1. Create one normalized vibe document per title (`1 title = 1 chunk` to keep retrieval 1:1 with `title_id` and avoid cross-title dilution).
  2. Concatenate verified vibe metadata in a front-loaded template (excluding hard-filter-only fields such as `runtime_min`, `platform`, `access_type`, `rating`, and `checked_date` so numeric/platform noise does not skew similarity):
     `{title} ({release_year}) | {type} | {language} | Genres: {genres} | Mood: {mood} | Themes: {themes} | Intensity: {intensity} | Watch with: {watch_with} | Keywords: {keywords} | {hook} {overview}`.
  3. Normalize whitespace and trim/truncate overly long `overview` text cleanly within a ~384-token safety cap (well inside the 512-token limit of `BAAI/bge-small-en-v1.5` / `all-MiniLM-L6-v2`) while preserving `genres`, `mood`, `themes`, and `keywords` at the front of the chunk.
  4. Save the generated `{title_id, chunk_text, word_count}` records to `data/processed/chunks.json` (and `data/processed/chunks.csv`) for Phase 3 embedding generation and TF-IDF fitting.
- **Exit Criteria:**
  - Every title in `data/processed/catalog.json` has a deterministic, non-empty `chunk_text` built strictly from dataset fields (`3,000` chunks, exact 1:1 with `title_id`).
  - Chunk lengths fit within the local embedding model's context window (≤ 512 tokens).

---

## Phase 3 — Embeddings and Vector Database

- **Goal:** Index all ~3,000 title chunks using a free, PyTorch-free, local CPU embedding model and a persistent local vector store (plus a TF-IDF fallback) that fits within Render's free-tier memory limit (512 MB RAM).
- **Tasks:**
  1. Compute dense 384-dim embeddings locally on CPU using **`fastembed`** (`BAAI/bge-small-en-v1.5` via ONNX Runtime — zero PyTorch, no API key).
  2. Store vectors, documents, `title_id`s, and flat metadata (`type`, `language`, `release_year`, `genres`, `mood`, `themes`, `intensity`, `watch_with`, `rating`, `free_to_watch`) in a persistent **ChromaDB** collection (`movie_buddy_titles`, cosine space) saved inside `data/chroma/`.
  3. Build and fit a `scikit-learn` **TF-IDF** vectorizer over the same chunks as a zero-dependency fallback when embedding models are disabled or memory-constrained.
  4. Persist the ChromaDB index in `data/chroma/` (and rebuild only if missing/stale) so online requests have fast vector lookup without re-embedding at startup.
- **Exit Criteria:**
  - ChromaDB collection at `data/chroma/` contains 100% of normalized `title_id`s (`3,000`) with exact 1:1 mapping and metadata.
  - Similarity search for sample vibe text (e.g., `"family thriller"`, `"light feel-good friendship"`) returns relevant `title_id`s locally with zero external API calls.

---

## Phase 4 — Retrieval (No-LLM Rule Parsing, Two-Stage Hard Filtering & Soft Ranking)

- **Goal:** Convert free-text user queries into structured constraints using deterministic rules (no LLM yet), enforce all hard filters via two-stage ChromaDB `where` pre-filtering + exact Python post-filtering, and rank surviving candidates by vibe relevance and diversity.
- **Tasks:**
  1. **Query Parser (`app/query_parser.py`):**
     - Implement dual parsing: Groq JSON mode (when `GROQ_API_KEY` is set) + deterministic rule-based fallback (regex & keyword maps) covering runtime (`"under 2 hours"`, `"less than 90 mins"`, `"short"`), seasons (`"one season"`, `"binge-worthy"`), access (`"free"` ≠ `"subscription"`), platforms (`"on Netflix"`), exclusions (`"no horror"`, `"not Hindi"`), and eras (`"old classics"`, `"after 2015"`).
     - Support short `session_id` state for follow-ups (`"something shorter"`, `"same but in Tamil"`).
     - Detect off-topic queries (polite scope reply) and vague queries (rank by rating/popularity + refinement hint).
  2. **Hard Filter Engine (`app/filters.py` — R7, R8, T10):**
     - Apply strict filters for `language` (original first, then dubbed audio with match source recorded), `type`, `runtime` (excluding `"unknown"` when a runtime limit is set), `max_seasons`, `access_types`, `platforms`, `min_rating`, `year_from`/`year_to`, and `exclude_genres`.
     - If 0 titles survive, return an explicit `"no exact match"` notice and optionally compute single-constraint relaxed near-matches, each labelled with the exact relaxed constraint (**R8**).
  3. **Soft Vibe Ranker (`app/ranker.py` — R3):**
     - Score survivors using vector similarity (from Phase 3) or TF-IDF cosine similarity.
     - Add small boosts for `rating` and multiple matched themes.
     - Apply a diversity pass (avoid franchise near-duplicates; spread across requested languages when quality allows) and slice to **≤ 5** results.
- **Exit Criteria:**
  - Hard constraints never leak violating titles (**T1**, **T7**, **T8**, **T10**).
  - Impossible queries produce honest `"no exact match"` + labelled near-matches or empty list (**T2**).
  - Never returns more than 5 results (**T9**).

---

## Phase 5 — Generation with Groq (and Template Fallback)

- **Goal:** Generate concise, engaging `hook` and `why_it_matches` explanations for the top ≤ 5 titles using Groq's free-tier API (zero local RAM impact on Render's 512 MB limit), with a zero-key deterministic template fallback.
- **Tasks:**
  1. Implement `app/explain.py` using the official `groq` Python SDK with **`openai/gpt-oss-20b`** (free tier, `temperature=0.2`, `max_tokens=500`, `timeout=8s`), and `llama-3.1-8b-instant` as an optional override via `GROQ_MODEL`.
  2. **System Prompt & Grounding:**
     - Pass **only** the verified dataset fields (`title`, `type`, `language`, `release_year`, `runtime_min`/`seasons`, `genres`, `mood`, `themes`, `hook`, `overview`) for the ≤ 5 selected titles and the user's query.
     - Instruct the model to recommend **only** retrieved titles (**R1**), reference **only** supplied facts (**R9**), reuse any existing dataset `hook`, and state clearly when nothing matches (**R8**).
     - Enforce `temperature=0.2`, `max_tokens=500`, and graceful fallback on `429` rate limits, timeouts, or missing `GROQ_API_KEY`.
  3. **Template Fallback (T6):**
     - `hook`: dataset tagline if present, otherwise trimmed first sentence of `synopsis`.
     - `why_it_matches`: deterministic sentence citing matched `tags`/`genres`, `language` (noting dubbed audio if applicable), and `runtime`/`seasons`.
- **Exit Criteria:**
  - With `GROQ_API_KEY` set, explanations are natural, ≤ 2 sentences, and reference only supplied dataset fields.
  - With `GROQ_API_KEY` unset or rate-limited, template fallback produces complete, accurate explanations with zero errors (**T6**).

---

## Phase 6 — Guardrails

- **Goal:** Guarantee in plain Python code (zero extra libraries or paid services) and system prompt rules that no unsafe/empty input, hallucinated title, unverified fact, illegal source, or unlabelled stale availability ever reaches the user (**R1–R9**).
- **Tasks:**
  1. **Pre-Retrieval Input Guardrail (`validate_input_query` in `app/validate.py`):**
     - Reject empty/whitespace-only queries, cap oversized inputs (`<= 500` chars), and strip/flag prompt-injection phrases before retrieval.
  2. **Post-LLM Output Guardrail (`validate_recommendations` in `app/validate.py`):**
     - **R1 (`T3`):** Verify every `title_id` exists in the normalized dataset store; drop any non-matching/hallucinated item.
     - **R2 (`T3`):** Overwrite/bind `title`, `type`, `release_year`, `language`, `runtime_min`/`seasons`, `rating`, `genres`, and India `availability` directly from the dataset record (never from LLM output).
     - **R3 (`T9`):** Enforce `len(results) <= 5`.
     - **R4 / R5:** Confirm only India (`IN`) availability rows from the dataset are included; if none exist, emit `"Streaming availability not found in dataset"`.
     - **R6 (`T5`):** Format `"Checked on: DD Mon YYYY"`, sort platforms matching requested `access_types` first, and attach `"may be outdated"` when `is_stale` is true (`> 30 days`).
     - **T4:** Ensure series cards display `"N season(s)"` (not movie runtime) and movie cards display `"Xh Ym"` (not seasons), handling `"unknown"` cleanly.
- **Exit Criteria:**
  - Injecting a fake title or altered metadata into the explainer/LLM step results in the fake title being stripped and facts remaining 100% dataset-accurate (**T3**, **T4**, **T5**).

---

## Phase 7 — UI

- **Goal:** Serve the single-page web UI (`ui/index.html`) directly from FastAPI (`app/main.py`) on Render, connecting example prompts, chat search, and editable filter chips end-to-end to the Phase 4–6 pipeline.
- **Tasks:**
  1. Serve `ui/index.html` at `GET /` from `app/main.py` without altering its visual design.
  2. Implement `POST /api/recommend` (pre-retrieval guardrail → `retrieve()` → `explain_recommendations()` → `validate_recommendations()`), `GET /api/health`, and `GET /api/meta`.
  3. Wire `ui/index.html` JavaScript to `POST /api/recommend` with `session_id` continuity, mapping Phase 6 validated cards, India availability rows, staleness badges, and empty/error states.
- **Exit Criteria:**
  - Opening `http://localhost:8000` loads the UI with zero console errors, works on mobile and desktop viewports, and completes the Section 1 example query end-to-end.

---

## Phase 8 — Testing

- **Goal:** Verify every hard rule, edge case, and acceptance criterion (`T1–T10`) via automated `pytest` tests and a documented 10-query evaluation run.
- **Tasks:**
  1. Write `tests/` covering **T1–T10**:
     - **T1:** Example query (`"Something light about friendship, Kannada or Hindi, under 2 hours, free to watch"`).
     - **T2:** Impossible query (`"Kannada documentary series under 20 minutes, free"`).
     - **T3:** Fake-title injection stripped by `validate.py`.
     - **T4:** Series vs. movie runtime/seasons formatting.
     - **T5:** Stale availability (`> 30 days`) shows `"may be outdated"`.
     - **T6:** Full functionality with no API key (`GROQ_API_KEY` unset).
     - **T7:** Language normalization (`"kannada"`, `"Kannada"`, `"KN"`).
     - **T8:** Exclusions (`"not Hindi"`, `"no horror"`).
     - **T9:** Max 5 results invariant.
     - **T10:** Missing runtime excluded from runtime-filtered queries.
  2. Run `pytest` and fix any failing edge cases.
  3. Run at least 10 varied queries (Tamil, Telugu, Malayalam, international, series, rent/buy, vague, off-topic) against the running app and record results in `docs/test_report.md`.
  4. Write `README.md` covering all required sections (3–4 line overview, setup/run commands, normalization, hard filters vs. vibe ranking, dataset-only guarantee, checked date/staleness, `"free"` definition, limitations/assumptions, and sample outputs).
- **Exit Criteria:**
  - `pytest` passes 100% of `T1–T10` with zero skipped assertions.
  - `docs/test_report.md` and `README.md` are complete.

---

## Phase 9 — Deploy on Render (Free Tier)

- **Goal:** Deploy Movie Buddy as a single free-tier Web Service on Render with low memory usage, automatic health checks, and environment-based secrets.
- **Tasks:**
  1. Add `render.yaml` (or configure Render Web Service manually):
     - **Runtime:** Python 3.11+
     - **Build Command:** `pip install -r requirements.txt`
     - **Start Command:** `uvicorn app.main:app --host 0.0.0.0 --port $PORT`
     - **Health Check Path:** `/api/health`
  2. Optimize for **Render Free Tier Limits** (512 MB RAM, 0.1 vCPU, 15-min idle spin-down):
     - Keep dependencies lean (avoid GPU PyTorch builds; prefer TF-IDF + `fastembed` or `cpu`-only `faiss` if embeddings are enabled, or TF-IDF fallback if RAM approaches 512 MB).
     - Load dataset and index once at FastAPI startup (`lifespan`), keeping per-request memory minimal.
  3. Set `GROQ_API_KEY` in Render's **Environment Variables** dashboard (optional—app still works via fallback if omitted).
  4. Smoke-test the live Render URL with `/api/health`, `/api/meta`, and the Section 1 example query in the UI.
- **Exit Criteria:**
  - Render build succeeds and service stays healthy under 512 MB RAM.
  - Public Render URL serves the UI and `POST /api/recommend` returns valid, dataset-grounded recommendations end-to-end.
