# EU AI Act extraction — completeness report

**Corpus status: COMPLETE**

- Inventory entries: 313
- Extracted records: 313
- Unresolved failures: 0

## Checks

| Check | Result | Detail |
| --- | --- | --- |
| `no_duplicate_records` | PASS | No duplicate unit_id in the dataset. |
| `every_inventory_entry_accounted_for` | PASS | Every inventory entry has a record or a recorded failure. |
| `no_records_outside_inventory` | PASS | No extracted record lies outside the inventory. |
| `no_slug_both_extracted_and_failed` | WARN | 54 units appear in both datasets. Re-run resolved failures are expected; stale failure rows should be pruned. |
| `no_unresolved_failures` | PASS | No unresolved extraction failures. |
| `count_article` | PASS | article: 119/119. |
| `count_recital` | PASS | recital: 180/180. |
| `count_annex` | PASS | annex: 14/14. |
| `no_empty_text` | PASS | Every record carries non-empty source text. |
| `text_sha256_matches` | PASS | Every text_sha256 recomputes correctly. |
| `no_website_summary_in_text` | PASS | No website explanatory Summary appears in legal text. |
| `no_amendment_badge_in_source_text` | PASS | No editorial amendment badge is present as source text. |
| `block_counts_consistent` | PASS | Block counters agree with the stored blocks. |
| `title_matches_inventory` | PASS | Page titles agree with the inventory. |
| `unit_type_matches_inventory` | PASS | Unit types agree with the inventory. |
| `provenance_present` | PASS | Every record carries URL, timestamp and HTML checksum. |
| `source_version_verified` | WARN | 313 records carry an unverified source version. The AI Act Explorer publishes no consolidation date; verifying it requires an independent cross-reference and owner approval. |
| `records_without_warnings` | WARN | 4 records carry non-fatal warnings; these are retained deliberately and listed in the report. |

## Offending units

- **no_slug_both_extracted_and_failed** (54): `article-104`, `article-106`, `article-109`, `article-112`, `article-16`, `article-20`, `article-24`, `article-32`, `article-35`, `article-38`, `article-46`, `article-49`, `article-60`, `article-80`, `article-83`, `article-86`, `article-89`, `article-91`, `article-94`, `article-96` … and 34 more
- **source_version_verified** (313): `article-1`, `article-2`, `article-3`, `article-4`, `article-4a`, `article-5`, `article-6`, `article-7`, `article-8`, `article-9`, `article-10`, `article-11`, `article-12`, `article-13`, `article-14`, `article-15`, `article-17`, `article-18`, `article-19`, `article-21` … and 293 more
- **records_without_warnings** (4): `annex-1`, `annex-8`, `article-1`, `article-10`

## Corpus statistics

- Total source-text characters: 605,110
- Total blocks: 1,705
- Editorial blocks excluded from source text: 4

| Unit type | Records | Characters | Blocks |
| --- | --- | --- | --- |
| article | 119 | 331,181 | 1,218 |
| recital | 180 | 225,667 | 180 |
| annex | 14 | 48,262 | 307 |

## Amendment overlay

- Records carrying at least one editorial amendment badge: 45 of 313
- `AMENDED`: 29 records
- `NEW`: 25 records
- `DELETED`: 3 records

Badges are website editorial annotations. They are stored as metadata and are excluded from `text`.

## Extraction warnings

- `article-1`: Upstream title defect: trailing apostrophe in source <h2>; raw title retained in section_title_raw.
- `article-10`: Website deletion placeholder excluded from source text: '5. Not present after the amendment.'
- `annex-1`: Website deletion placeholder excluded from source text: '1. Not present after the amendment.'
- `annex-8`: Website deletion placeholder excluded from source text: '7) Not present after the amendment.'
- `annex-8`: Website deletion placeholder excluded from source text: '9) Not present after the amendment.'

## Recorded failures

| Unit | Error | Status | Attempts | Message |
| --- | --- | --- | --- | --- |
| `article-16` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-16: HTTP 429 |
| `article-20` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-20: HTTP 429 |
| `article-24` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-24: HTTP 429 |
| `article-32` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-32: HTTP 429 |
| `article-35` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-35: HTTP 429 |
| `article-38` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-38: HTTP 429 |
| `article-46` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-46: HTTP 429 |
| `article-49` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-49: HTTP 429 |
| `article-60` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-60: HTTP 429 |
| `article-80` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-80: HTTP 429 |
| `article-83` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-83: HTTP 429 |
| `article-86` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-86: HTTP 429 |
| `article-89` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-89: HTTP 429 |
| `article-91` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-91: HTTP 429 |
| `article-94` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-94: HTTP 429 |
| `article-96` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-96: HTTP 429 |
| `article-104` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-104: HTTP 429 |
| `article-106` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-106: HTTP 429 |
| `article-109` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-109: HTTP 429 |
| `article-112` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/article-112: HTTP 429 |
| `recital-2` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-2: HTTP 429 |
| `recital-5` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-5: HTTP 429 |
| `recital-8` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-8: HTTP 429 |
| `recital-13` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-13: HTTP 429 |
| `recital-16` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-16: HTTP 429 |
| `recital-18` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-18: HTTP 429 |
| `recital-23` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-23: HTTP 429 |
| `recital-25` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-25: HTTP 429 |
| `recital-28` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-28: HTTP 429 |
| `recital-31` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-31: HTTP 429 |
| `recital-34` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-34: HTTP 429 |
| `recital-37` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-37: HTTP 429 |
| `recital-43` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-43: HTTP 429 |
| `recital-46` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-46: HTTP 429 |
| `recital-49` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-49: HTTP 429 |
| `recital-52` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-52: HTTP 429 |
| `recital-55` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-55: HTTP 429 |
| `recital-58` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-58: HTTP 429 |
| `recital-61` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-61: HTTP 429 |
| `recital-64` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-64: HTTP 429 |
| `recital-67` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-67: HTTP 429 |
| `recital-90` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-90: HTTP 429 |
| `recital-93` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-93: HTTP 429 |
| `recital-96` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-96: HTTP 429 |
| `recital-99` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-99: HTTP 429 |
| `recital-102` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-102: HTTP 429 |
| `recital-117` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-117: HTTP 429 |
| `recital-120` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-120: HTTP 429 |
| `recital-122` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-122: HTTP 429 |
| `recital-132` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-132: HTTP 429 |
| `recital-147` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-147: HTTP 429 |
| `recital-150` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-150: HTTP 429 |
| `recital-153` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-153: HTTP 429 |
| `recital-168` | FetchError | 429 | 5 | Exhausted 5 attempts for https://ai-act-service-desk.ec.europa.eu/en/ai-act/recital-168: HTTP 429 |

## Source version

`source_version` is `null` and `source_version_status` is `unverified` for every record. The AI Act Explorer publishes no consolidation date. The served text is demonstrably an amended consolidated version: articles 4a, 60a and 75a-75d do not exist in Regulation (EU) 2024/1689 as adopted, and pages carry AMENDED, NEW and DELETED badges. Establishing the authoritative version requires an independent cross-reference, which is outside this mission.
