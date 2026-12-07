# Movie Buddy — System Architecture

> Derived from [problemStatement.md](file:///c:/Users/Nishanth/Desktop/movie%20buddy/docs/problemStatement.md).
> **Design Principle:** Separate **Offline Ingestion** (dataset loading, normalization, and index building) from **Online Retrieval** (query parsing, hard filtering, vibe ranking, explanation, and strict dataset validation) so every recommendation is fast, deterministic on hard constraints, and 100% grounded in the dataset.

---

## 1. High-Level System Overview

```mermaid
flowchart LR
  subgraph OFFLINE["Offline Ingestion (Startup / Batch)"]
    RAW["Raw Dataset<br/>data/movie_buddy_starter_3000.xlsx"] --> LOAD["Loader & Normaliser<br/>app/loader.py"]
    LOAD --> STORE["Normalized Catalog &<br/>India Availability Store"]
    STORE --> IDX["Vibe Index<br/>TF-IDF / Optional Embeddings"]
  end

  subgraph ONLINE["Online Retrieval (Per Request)"]
    UI["Web UI / API Client<br/>web/"] --> API["FastAPI Server<br/>POST /api/recommend"]
    API --> PARSE["Query Parser<br/>LLM JSON + Rule Fallback"]
    PARSE --> FILTER["Hard Filter Engine<br/>app/filters.py"]
    STORE --> FILTER
    FILTER --> RANK["Soft Vibe Ranker<br/>app/ranker.py"]
    IDX --> RANK
    RANK --> EXPLAIN["Explainer<br/>LLM / Template Fallback"]
    EXPLAIN --> VALIDATE["Guardrail Validator<br/>app/validate.py (R1, R2)"]
    STORE --> VALIDATE
    VALIDATE --> API
  end
```

---

## 2. Offline Ingestion & Indexing

Offline ingestion runs at application startup (or as a pre-build step for profiling) and **never modifies** the original dataset file.

### 2.1 Pipeline Steps

1. **Dataset Profiling (One-Time / Dev Step):**
   - Inspects schema, row count (~3,000 titles), null rates, distinct values for `language`, `type`, and `access_type`, plus 5 sample rows.
   - Writes summary to `docs/dataset_profile.md`.
2. **Load & Join (`app/loader.py`):**
   - Reads title rows and any joinable availability tables from `data/movie_buddy_starter_3000.xlsx`.
   - Assigns a stable internal `title_id` if one is missing.
   - Logs rows with missing critical fields without crashing; sets missing values to `"unknown"` (never guessed).
3. **Normalization Rules:**
   - `language`: canonicalizes variants (e.g., `"kannada"`, `"KN"` → `"Kannada"`), separating original language vs. available audio/dubbed languages.
   - `type`: normalizes to `"movie"` or `"series"`.
   - `runtime`: integer minutes for movies; preserves `seasons` (and optional episode count/runtime) for series. Unknown runtimes remain `"unknown"`.
   - `access_type`: normalizes to `"subscription"`, `"free"`, `"rent"`, or `"buy"`.
   - `rating`: float with tracked scale (e.g., IMDb 10-point).
   - `dates`: ISO `YYYY-MM-DD` format for `checked_date`.
   - Multi-valued fields (`genres`, `languages`, `platforms`): parsed into clean lists.
4. **India Availability & Staleness Tagging:**
   - Filters availability rows to **India only** (**R5**).
   - Preserves all `(platform, access_type, price, checked_date)` rows per title.
   - Computes staleness flag: `is_stale = (today - checked_date) > 30 days` (**R6**).
5. **Vibe Document & Search Index Construction:**
   - Builds one text document per title from `genres + tags + themes + synopsis + mood keywords`.
   - Fits a `scikit-learn` **TF-IDF** vectorizer (always available, zero paid API) and optionally computes local `sentence-transformers` embeddings for semantic vibe matching.

### 2.2 Offline Ingestion Flow

```mermaid
flowchart TD
  A["Raw Excel File<br/>data/movie_buddy_starter_3000.xlsx"] --> B["Read Title &<br/>Availability Sheets"]
  B --> C["Assign Stable IDs &<br/>Log Missing Fields"]
  C --> D["Normalize Fields<br/>language, type, runtime,<br/>access_type, rating, ISO dates"]
  D --> E["Filter Availability<br/>to India Only (R5)"]
  E --> F["Flag Stale Entries<br/>checked_date > 30 days (R6)"]
  F --> G["In-Memory Normalized<br/>Title & Availability Store"]
  D --> H["Build Vibe Document<br/>genres + tags + themes + synopsis"]
  H --> I["Fit TF-IDF Matrix<br/>+ Optional Local Embeddings"]
```

---

## 3. Online Retrieval, Ranking & Validation

Online retrieval handles each user request via `POST /api/recommend` with optional `session_id` state for follow-up queries (e.g., `"something shorter"`, `"same but in Tamil"`).

### 3.1 Pipeline Steps

1. **Session Merge & Query Understanding (`app/query_parser.py`):**
   - If `session_id` has a prior structured query and the new input is a follow-up refinement, merges deltas onto the previous query state.
   - Parses free text into the structured query JSON (`vibe_text`, `moods`, `themes`, `languages`, `type`, `max_runtime_min`, `min_runtime_min`, `max_seasons`, `access_types`, `platforms`, `min_rating`, `year_from`, `year_to`, `exclude_genres`, `ambiguities`).
   - Uses **LLM JSON output** when `ANTHROPIC_API_KEY` or `GEMINI_API_KEY` is configured, and falls back seamlessly to a **rule-based parser** (regex + keyword maps) when no key is set.
   - Detects off-topic (non-movie/series) queries and returns a polite scope message; flags vague queries (e.g., `"something good"`) with a helpful refinement hint.
2. **Hard Filtering (`app/filters.py` — R7, R8, T10):**
   - Enforces all hard constraints strictly as filters: `language` (original language first, then dubbed audio, recording which matched), `type`, `runtime` (excluding `"unknown"` when a runtime filter is active), `seasons`, `access_type` (`"free"` never matches `"subscription"`), `platforms`, `year`, `min_rating`, and `exclude_genres`.
   - **Zero-Match Relaxation (R8):** If 0 titles pass all filters, returns an explicit `"no exact match"` notice and optionally runs controlled single-constraint relaxations, labelling each near-match with the exact constraint relaxed.
3. **Soft Vibe Ranking & Diversity (`app/ranker.py`):**
   - Scores surviving candidates against `vibe_text`, `moods`, and `themes` using local embeddings (if enabled) or TF-IDF/BM25 cosine similarity.
   - Applies small boosts for `rating` and multi-theme matches.
   - Applies a light diversity pass (avoid near-duplicates/same franchise; spread across requested languages when quality allows).
   - Selects **up to 5** top titles (**R3**).
4. **Explanation Generation (`app/explain.py` — R9):**
   - Generates a one-line `hook` (reusing dataset tagline if present, or trimmed first sentence of synopsis) and a 1–2 sentence `why_it_matches` tied to real dataset fields.
   - Uses LLM (supplied **only** with the title's dataset record + user query) or deterministic template fallback with no API key.
5. **Guardrail Validation (`app/validate.py` — R1, R2, R4, R6):**
   - Verifies every `title_id` exists in the dataset store; drops any unverified or hallucinated item.
   - Overwrites/binds all displayed metadata (`year`, `language`, `runtime`, `seasons`, `rating`, `platforms`, `access_type`, `checked_date`) directly from the dataset record.
   - Orders India availability rows with matching `access_type` first, attaches `"may be outdated"` where `is_stale` is true, or shows `"Streaming availability not found in dataset"` when empty.

### 3.2 Online Retrieval Flow

```mermaid
flowchart TD
  Q["User Query +<br/>Optional session_id"] --> PARSE["Query Parser<br/>LLM JSON / Rule Fallback"]
  PARSE --> TOPIC{"About movies<br/>or series?"}
  TOPIC -- "No" --> OFF["Polite Off-Topic<br/>Response"]
  TOPIC -- "Yes" --> FILT["Hard Filter Engine (R7)<br/>India Only, Lang, Type,<br/>Runtime, Access, Exclusions"]
  FILT --> COUNT{"Survivors > 0?"}
  COUNT -- "No" --> RELAX["Honest No-Match Notice +<br/>Labelled Relaxed Matches (R8)"]
  COUNT -- "Yes" --> RANK["Soft Vibe Ranking<br/>TF-IDF / Embeddings +<br/>Rating & Diversity Boost"]
  RELAX --> RANK
  RANK --> TOP5["Select Top <= 5<br/>Titles (R3)"]
  TOP5 --> EXP["Generate Hook &<br/>Why It Matches (R9)<br/>LLM or Template"]
  EXP --> VAL["Guardrail Validator<br/>Verify IDs & Bind Facts<br/>from Dataset (R1, R2)"]
  VAL --> RESP["JSON Response +<br/>Rendered UI Cards"]
```

### 3.3 End-to-End Request Sequence

```mermaid
sequenceDiagram
  participant U as "User / Web UI"
  participant A as "FastAPI (app/main.py)"
  participant P as "Query Parser"
  participant F as "Filters & Ranker"
  participant E as "Explainer & Validator"
  participant D as "Normalized Dataset Store"

  U->>A: "POST /api/recommend {query, session_id}"
  A->>P: "Parse query + merge session state"
  P-->>A: "StructuredQuery JSON"
  A->>F: "Apply hard filters (R7)"
  F->>D: "Query normalized titles & India availability"
  D-->>F: "Filtered candidates"
  F->>F: "Score vibe + diversity, take <= 5 (R3)"
  F-->>A: "Top <= 5 candidates"
  A->>E: "Build hook & why_it_matches (R9)"
  E->>D: "Validate title_id & bind facts (R1, R2)"
  D-->>E: "Verified dataset records"
  E-->>A: "Validated RecommendationCards[]"
  A-->>U: "200 OK {parsed_query, results[], notes[]}"
```

---

## 4. Module & API Mapping

| Component | Path | Responsibility |
|---|---|---|
| API & Static UI | `app/main.py` | FastAPI app, `POST /api/recommend`, `GET /api/health`, `GET /api/meta`, serves `web/` |
| Data Loader | `app/loader.py` | Reads Excel, normalizes fields, filters India availability, flags stale dates |
| Query Parser | `app/query_parser.py` | LLM JSON parser + regex/keyword fallback + session follow-up merging |
| Hard Filters | `app/filters.py` | Strict constraint filtering, unknown-runtime exclusion, R8 relaxation labels |
| Vibe Ranker | `app/ranker.py` | TF-IDF / optional local embeddings scoring, rating boost, diversity pass |
| Explainer | `app/explain.py` | LLM or template-based `hook` and `why_it_matches` grounded in dataset fields |
| Validator | `app/validate.py` | R1/R2 enforcement: strips unknown IDs and binds all displayed facts from store |
| Schemas | `app/schemas.py` | Pydantic models for `StructuredQuery`, `AvailabilityRow`, `RecommendationCard`, API responses |

---

## 5. Guardrails Enforcement Matrix

| Rule | Where Enforced | Mechanism |
|---|---|---|
| **R1** (No invented titles) | `app/validate.py` | `title_id` lookup against normalized store; drop any non-match |
| **R2** (Dataset-only facts) | `app/validate.py` | All card fields populated from dataset record, never LLM output |
| **R3** (Max 5 results) | `app/ranker.py` & `app/validate.py` | Hard slice `[:5]` |
| **R4 / R5** (Legal, India-only) | `app/loader.py` & `app/filters.py` | Ingestion drops non-India rows; only dataset platforms are rendered |
| **R6** (Checked date & staleness) | `app/loader.py` & `app/validate.py` | ISO date formatting + `> 30 days` `"may be outdated"` flag |
| **R7 / R8** (Hard filters & honest relaxation) | `app/filters.py` | Strict boolean predicates; explicit relaxation reason tags when 0 exact matches |
| **R9** (Grounded explanations) | `app/explain.py` | Prompt/template restricted to title's `genres`, `tags`, `themes`, `synopsis` |
