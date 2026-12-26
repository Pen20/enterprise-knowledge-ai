# EU AI Act full-text extraction

How to reproduce the EU AI Act corpus, what the records mean, and what is
**not** established by a successful run.

## 1. Scope

The pipeline turns the provision inventory in
`data/manifests/eu_act_links.json` (313 entries: 119 articles, 180 recitals,
14 annexes) into a structured JSONL dataset, plus a completeness report.

It covers retrieval, parsing, provenance capture, validation and reporting.
It does **not** perform chunking, embedding, indexing or retrieval; those are
later steps and are deliberately absent.

## 2. Prerequisites

Python 3.14 with the project virtual environment. No dependency was added for
this pipeline; it uses `requests`, `beautifulsoup4`, `lxml` and `pydantic`,
which were already installed.

The project is not yet an installable package, so `src` is placed on the
import path explicitly: the CLI does this itself, and `tests/conftest.py`
does it for the test suite. Adding a `pyproject.toml` is a project-foundation
decision and was left to the project owner.

## 3. Reproducing the extraction

Full corpus, resuming any previous run:

```bash
.venv/bin/python scripts/extract_eu_act.py
```

Useful variants:

```bash
# A few provisions only.
.venv/bin/python scripts/extract_eu_act.py \
    --only article-1 --only annex-1 --only recital-180

# One unit type, first 20 entries.
.venv/bin/python scripts/extract_eu_act.py --unit-type annex --limit 20

# Re-validate and re-render the report without any network access.
.venv/bin/python scripts/extract_eu_act.py --report-only

# Slow down if the site pushes back.
.venv/bin/python scripts/extract_eu_act.py --min-interval 3.0

# Discard previous outputs and start over. The only destructive option.
.venv/bin/python scripts/extract_eu_act.py --force
```

Exit codes: `0` all checks passed, `1` at least one check failed, `2` bad
invocation.

### Outputs

| Path | Contents |
| --- | --- |
| `data/processed/eu_ai_act/provisions.jsonl` | One `Provision` per line |
| `data/processed/eu_ai_act/failures.jsonl` | One `FailureRecord` per failure |
| `data/processed/eu_ai_act/state.json` | Checkpoint index |
| `reports/eu_ai_act_extraction_report.md` | Completeness report |
| `reports/eu_ai_act_extraction_report.json` | Same, machine-readable |

`data/processed/` is git-ignored. The dataset is reproducible from the
manifest and is not intended to be committed.

### Resumability

A run is resumable: provisions already present in `provisions.jsonl` are
skipped unless `--no-resume` is passed, so an interrupted run can simply be
restarted. Records are appended one line at a time with `flush` + `fsync`,
and `state.json` is replaced atomically via `os.replace`. A line truncated
by a crash is ignored on reload, and the unit is re-fetched.

Units that previously failed **are** retried, because failures are usually
transient. A failure row that a later run resolves is reported as a warning,
not an error.

### Rate limiting

The site sits behind CloudFront and burst-limits with HTTP 429 even at modest
rates; this was observed during development at a 1.5 s interval. 429 and
5xx are therefore treated as transient and retried with exponential backoff
(2/4/8/16/32 s, honouring `Retry-After` up to 60 s), five attempts per URL.
Other statuses, such as 404, are not retried. A full run is 313 sequential
requests and takes roughly ten minutes.

## 4. Record structure

Three tiers of content are kept strictly separate, so that a consumer can
never mistake commentary or inference for the law.

| Tier | Where | Meaning |
| --- | --- | --- |
| Authoritative source text | `blocks[]` with `is_source_text: true`, joined into `text` | Text of the Regulation as served |
| Website editorial content | `blocks[]` with `is_source_text: false` and an `editorial_reason` | Added by the Explorer, excluded from `text` |
| Derived interpretation | `blocks[].derived_*` | Our inference, never source data |

`text` contains authoritative blocks only. Use it for retrieval and
citation. Use `blocks` to audit an extraction.

Key provenance fields: `source_url`, `retrieved_at`, `http_etag`,
`http_last_modified`, `html_sha256` (checksum of the raw response bytes) and
`text_sha256` (checksum of `text`). `warnings` records non-fatal anomalies
and is never suppressed.

## 5. Source structure, as verified

Established by inspecting live pages for all three unit types. The fixtures
in `tests/fixtures/eu_ai_act/` pin this structure so a site change breaks a
test rather than the dataset.

1. **Legal text lives in `article .cnt-parag-content`**, for articles,
   recitals and annexes alike.
2. **The website's explanatory "Summary" sits outside that element.** It is
   therefore excluded by construction. The parser asserts this instead of
   assuming it, and `test_summary_is_actually_present_in_the_article_fixture`
   guards against the check passing vacuously.
3. **There is no list or table markup.** No `<ul>`, `<ol>`, `<li>` or
   `<table>` appears anywhere in the content. Every block is a `<p>`, some
   wrapped in a `<div>` (most of Annex I is wrapped this way). Enumeration
   exists only as text, which is why hierarchy is *derived* rather than read.
4. **`<br>` is a meaningful line boundary** and becomes a newline.

### Amendment overlay

The Explorer serves an **amended consolidated** text and marks it up
editorially: a badge paragraph `p.ecl-label` containing a bare word —
`AMENDED`, `NEW`, `DELETED` — precedes the block it annotates, and amended
passages carry `ecl-u-bg-*` highlight classes.

Those badge words are website annotations, not legislative text. They are
captured as `blocks[].amendment_marker` and in
`amendment_markers_present`, and are excluded from `text`. The earlier
exploratory script `scripts/test_eu_act_extraction.py` collected every `<p>`
indiscriminately and so interleaved the literal strings `DELETED` and `NEW`
into the legal text; that is the specific defect this pipeline fixes.

Where an amendment removes content, the Explorer substitutes its own prose,
e.g. `"1. Not present after the amendment."` in Annex I. That is marked
`is_source_text: false` with `editorial_reason: "deleted_placeholder"` and
excluded from `text`.

### Derived hierarchy

`derived_enumerator`, `derived_enumerator_kind`, `derived_depth` and
`derived_is_ambiguous` are inferred from leading text tokens:

| Kind | Example | Depth |
| --- | --- | --- |
| `annex` | `ANNEX III` | 0 |
| `section` | `Section A.` | 0 |
| `arabic` | `1.`, `4a.` | 1 |
| `parenthesized` | `(1)` | 1 |
| `letter` | `(a)`, `(aa)` | 2 |
| `roman` | `(iv)`, `(viii)` | 3 |
| `letter_or_roman` | `(i)`, `(ii)`, `(v)`, `(x)`, `(xx)` | 2, ambiguous |

Unnumbered continuations and headings get `null`, which is the honest answer:
the source supplies no enumeration to read.

`(i)` is genuinely ambiguous — Roman numeral *i*, or letter *i* in an
`(a)...(h),(i)` sequence — and is reported as `letter_or_roman` with
`derived_is_ambiguous: true` rather than guessed. `(c)`, `(d)`, `(l)`, `(m)`
and `(cc)` are read as letters: they are formally Roman 100, 500, 50, 1000
and 200, but no enumerated list reaches those positions.

### Two upstream anomalies investigated

**Article 1 title, trailing apostrophe.** The Explorer's own title for
Article 1 is `Article 1: Subject matter'`. The stray apostrophe is present in
both the page `<h2>` and its `og:title`, so it is an upstream data defect,
not a parsing artefact, and it is the only such title among the 313. It is
handled without hiding it: `section_title_raw` keeps the verbatim string,
`section_title` holds the normalised form, `title_normalizations` records
`stripped_trailing_apostrophe`, and a warning is attached to the record.

**Recital 180 text, trailing comma.** Not a defect, and deliberately *not*
"fixed". Recital 180 is the last recital of the preamble, and EU legislative
drafting ends each recital with a comma, the final one leading into the
enacting terms. The comma is authentic source text; stripping it would
corrupt the provision.

## 6. Source version: unverified

**`source_version` is `null` and `source_version_status` is `"unverified"`
for every record.** This is a deliberate refusal to assert what has not been
established, and a run that completes successfully does not change it.

The Explorer publishes no consolidation date, in page metadata or in visible
text. What *is* established is that the served text is not the Regulation as
adopted:

- Articles `4a`, `60a`, `75a`, `75b`, `75c` and `75d` appear in the
  inventory. Regulation (EU) 2024/1689 as adopted has 113 articles, 1–113
  with no letter suffixes; the inventory holds 119.
- Pages carry `AMENDED`, `NEW` and `DELETED` badges.
- Article 1(2)(g) as served refers to "small mid-cap enterprises (SMCs)",
  wording absent from the adopted text.

Each record therefore stores what can be observed —
`source_version_evidence` with the HTTP `ETag`, `Last-Modified`, and the
amendment badges seen — and the validation report states the limitation.
The corresponding check is reported as a **warning**, not a pass.

Resolving the version requires cross-referencing an authoritative source such
as EUR-Lex. That introduces a new external source and is outside this
mission's scope; it needs the project owner's approval.

## 7. Validation

```bash
.venv/bin/python scripts/extract_eu_act.py --report-only
```

The governing rule: **every inventory entry must have either an extraction
record or an explicitly recorded failure, and the corpus is not complete
while any unresolved failure or failed check remains.** `is_complete` is true
only when no check failed, there are no unresolved failures, and the record
count equals the inventory count.

Checks performed:

- *Coverage* — no duplicate `unit_id`; every inventory entry accounted for;
  no record outside the inventory; no unresolved failures; a slug both
  extracted and failed is a warning.
- *Counts* — 119 articles, 180 recitals, 14 annexes.
- *Content integrity* — no empty text; `text_sha256` recomputes; no website
  Summary in legal text; no amendment badge as source text; block counters
  agree with stored blocks.
- *Inventory cross-check* — unit types match; titles match (warning, since
  recital titles are bare numbers by design).
- *Provenance* — URL, timestamp and HTML checksum present on every record.
- *Honesty* — unverified source version and per-record warnings are surfaced
  as warnings rather than silently passing.

## 8. Tests

```bash
.venv/bin/python -m pytest tests/unit -q
.venv/bin/ruff check src/enterprise_knowledge scripts tests
```

The suite is fully offline. `parser.py` performs no network access, so every
parsing rule is tested against saved fixtures in `tests/fixtures/eu_ai_act/`,
trimmed to the `<article>` element — the only part of a page the parser
reads, and which still contains the Summary whose exclusion is under test.
The fetcher is tested with a fake session and a patched `time.sleep`, so
retry, backoff and `Retry-After` handling are verified without waiting or
touching the network.

## 9. What a successful run does not prove

A clean run means every inventory entry was retrieved and parsed under the
rules above. It does **not** establish:

- **Legal completeness.** Coverage is measured against the inventory, which
  was itself scraped from the Explorer. A provision the Explorer omits would
  be missing from both, and the check could not see it.
- **A verified source version.** See section 6.
- **Legal accuracy.** The text is as served by the Explorer. It has not been
  diffed against the Official Journal.
- **Fitness of the derived hierarchy.** `derived_*` fields are inference, not
  source structure, and ambiguous enumerators are flagged rather than
  resolved.

Records are stamped `extraction_status: "extracted_unvalidated"`. Nothing in
this pipeline promotes them to `"validated"`; that would require the
independent checks above.
