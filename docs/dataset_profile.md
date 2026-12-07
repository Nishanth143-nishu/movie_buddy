# Movie Buddy — Dataset Profile

> Generated from `data/movie_buddy_starter_3000.xlsx` without modifying the source file.

## Sheet Row Counts
- **Titles:** 3000 rows, 39 columns
- **Where to watch:** 8886 rows, 7 columns (all India `IN`)
- **Data dictionary:** 46 rows
- **Sources and credits:** 5 rows

## Distinct Values (Normalized)

### `type`
- `movie`: 2477
- `series`: 523

### `language`
- `English`: 1100
- `Hindi`: 450
- `Tamil`: 250
- `Telugu`: 250
- `Malayalam`: 250
- `Kannada`: 250
- `Korean`: 200
- `Japanese`: 120
- `Spanish`: 80
- `French`: 50

### `access_type` (Where to watch)
- `subscription`: 4472
- `rent`: 2103
- `buy`: 1274
- `free`: 1037

## Null Rates (`Titles`)

| Column | Null Count | Null % |
|---|---|---|
| `title_id` | 0 | 0.0% |
| `type` | 0 | 0.0% |
| `title` | 0 | 0.0% |
| `original_title` | 0 | 0.0% |
| `language` | 0 | 0.0% |
| `industry` | 0 | 0.0% |
| `origin_country` | 0 | 0.0% |
| `release_year` | 0 | 0.0% |
| `era` | 0 | 0.0% |
| `runtime_min` | 285 | 9.5% |
| `length_bucket` | 285 | 9.5% |
| `seasons` | 2477 | 82.57% |
| `episodes` | 2477 | 82.57% |
| `binge_hours` | 2749 | 91.63% |
| `status` | 2477 | 82.57% |
| `certification_in` | 1226 | 40.87% |
| `genres` | 28 | 0.93% |
| `keywords` | 632 | 21.07% |
| `mood` | 0 | 0.0% |
| `themes` | 1286 | 42.87% |
| `intensity` | 0 | 0.0% |
| `watch_with` | 0 | 0.0% |
| `content_notes` | 2449 | 81.63% |
| `hook` | 0 | 0.0% |
| `overview` | 0 | 0.0% |
| `director_or_creator` | 92 | 3.07% |
| `top_cast` | 15 | 0.5% |
| `rating` | 14 | 0.47% |
| `vote_count` | 0 | 0.0% |
| `popularity` | 0 | 0.0% |
| `streaming_in` | 0 | 0.0% |
| `free_to_watch` | 0 | 0.0% |
| `watch_page_url` | 0 | 0.0% |
| `poster_url` | 4 | 0.13% |
| `tmdb_url` | 0 | 0.0% |
| `imdb_url` | 5 | 0.17% |
| `has_plot` | 0 | 0.0% |
| `search_text` | 0 | 0.0% |
| `data_as_of` | 0 | 0.0% |

## 5 Sample Cleaned Titles

- **m_1726** | `movie` | **Iron Man** (2008, English) | runtime=126 | rating=7.7 | genres=['Action', 'Science Fiction', 'Adventure'] | India: JioHotstar (Subscription), YouTube (Rent), YouTube (Buy)
- **m_687163** | `movie` | **Project Hail Mary** (2026, English) | runtime=157 | rating=8.6 | genres=['Science Fiction', 'Adventure'] | India: Amazon Prime Video (Subscription), Apple TV (Rent), Amazon (rent or buy) (Rent)
- **m_299534** | `movie` | **Avengers: Endgame** (2019, English) | runtime=181 | rating=8.2 | genres=['Adventure', 'Science Fiction', 'Action'] | India: JioHotstar (Subscription), VI movies and tv (Subscription), YouTube (Rent)
- **m_755898** | `movie` | **War of the Worlds** (2025, English) | runtime=91 | rating=4.0 | genres=['Science Fiction', 'Thriller'] | India: Amazon Prime Video (Subscription)
- **m_1339713** | `movie` | **Obsession** (2026, English) | runtime=109 | rating=8.2 | genres=['Horror', 'Thriller'] | India: JioHotstar (Subscription), Apple TV (Rent), ZEE5 (Rent)
