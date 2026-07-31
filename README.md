# AI Data Steward

[![CI](https://github.com/shaifalisingh/ai-data-steward/actions/workflows/ci.yml/badge.svg)](https://github.com/shaifalisingh/ai-data-steward/actions/workflows/ci.yml)

## Problem

Every company has thousands of tables. Nobody knows what a given table
means, who owns it, whether it contains PII, or whether the one comment
someone wrote on it in 2019 is still accurate. Writing that metadata by
hand doesn't scale, and it goes stale the moment the schema changes under
it.

This project generates that metadata automatically, from the schema and
data that actually exist right now: a business description and
per-column documentation, a PII classification for every column, an
owner recommendation, and a working example query -- written back into
the warehouse's own native metadata (`COMMENT ON`, tags), not a
side-database nobody will ever open.

## Why Ollama, not Snowflake Cortex

The obvious way to build this on Snowflake is `SNOWFLAKE.CORTEX.COMPLETE`.
It doesn't work here -- confirmed by calling it directly, not assumed
from docs:

```
$ SELECT SNOWFLAKE.CORTEX.COMPLETE('claude-3-5-sonnet', 'Reply with exactly the word: OK')
ProgrammingError: 399258 (0A000): AI function COMPLETE is not available for trial accounts.
```

Every other Cortex AI function returns the identical error, called directly:
`SENTIMENT`, `SUMMARIZE`, `EXTRACT_ANSWER`, `CLASSIFY_TEXT` -- Cortex is
blanket-disabled on Snowflake trial accounts, not just the flagship
`COMPLETE` function. (The original plan was Anthropic's API instead --
the key itself was valid, but the account had no credit balance:
`Your credit balance is too low to access the Anthropic API`.)

So every LLM call in this project goes to **Ollama**, running locally,
free, no account: `gemma4:latest` via raw HTTP to `localhost:11434/api/generate`
with `"format"` set to a full JSON Schema dict (not bare `"format": "json"`) --
verified directly to produce clean, schema-conforming output. This is
the portfolio's first *structured extraction* use of Ollama, not
tool-calling like [langgraph-agent](https://github.com/shaifalisingh/langgraph-agent)'s
`ChatOllama` -- no chat history, no tool schema, just one JSON Schema
per call and independent `jsonschema.validate()` on every response,
since Ollama's `format` constraint is a strong hint on a local model,
not a guarantee.

Snowflake itself is still real and central here -- the schema
introspection, the row sampling, the `COMMENT ON`/`CREATE TAG` write-back,
the `ACCESS_HISTORY` owner attribution, the live search UI, all of it
runs against a real trial account. Only the LLM inference moved local.

## Client journey

```
1. python scripts/verify_snowflake_features.py   -- go/no-go: COMMENT ON / CREATE TAG actually work
2. python scripts/run_steward.py                 -- introspect -> generate -> validate -> write back
3. python scripts/run_web.py                      -- browse the generated catalog, live
```

```
Snowflake (real: GARDEN_PLANTS, LIBRARY_CARD_CATALOG, SOCIAL_MEDIA_FLOODGATES
           + PII_PLAYGROUND, a schema this project creates with
           deliberately-fake PII to prove classification actually works)
        |
        v   steward/introspect.py: INFORMATION_SCHEMA + safe row sampling
        v   (VARIANT truncated, BINARY/GEOGRAPHY never fetched)
   artifacts/catalog_snapshot.json
        |
        v   steward/ollama_client.py: localhost:11434, JSON Schema format,
        v   temperature=0, bounded retry (3x) + jsonschema.validate()
        |
        +--> steward/glossary.py     -> table + column business descriptions
        +--> steward/pii.py          -> PII classification, ONE COLUMN PER CALL
        +--> steward/sql_examples.py -> generate SQL -> EXPLAIN -> execute
        |                                LIMIT 1 against real Snowflake ->
        |                                1 corrective retry on failure
        v
   steward/owner.py: SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY, query_tag-filtered
        (real attribution by user_name, never LLM-guessed)
        |
        v   steward/catalog_writeback.py
        v
   COMMENT ON TABLE/COLUMN (native)      CREATE/SET/UNSET TAG PII_CATEGORY (native)
   STEWARD_META.CATALOG.* (tracking: confidence, reasoning, SQL, owner)
        |
        v
   web/app.py (Flask): search, table detail (live TAG_REFERENCES_ALL_COLUMNS
   query, not a cached copy), PII inventory report
```

```mermaid
flowchart TD
    SF[("Snowflake\nreal tables + PII_PLAYGROUND")]
    INTRO["introspect.py\nINFORMATION_SCHEMA + sampling"]
    OLLAMA["ollama_client.py\nlocalhost:11434, JSON Schema format"]
    GLOSS["glossary.py"]
    PII["pii.py\none column per call"]
    SQLEX["sql_examples.py\ngenerate -> EXPLAIN -> execute LIMIT 1"]
    OWNER["owner.py\nACCESS_HISTORY, real attribution"]
    WRITE["catalog_writeback.py"]
    META[("STEWARD_META.*\nCOMMENT + TAG + tracking tables")]
    WEB["web/app.py\nlive queries, not cached"]

    SF --> INTRO --> OLLAMA
    OLLAMA --> GLOSS --> WRITE
    OLLAMA --> PII --> WRITE
    OLLAMA --> SQLEX --> WRITE
    SF --> SQLEX
    SF --> OWNER --> WRITE
    WRITE --> META
    META --> WEB
    SF -.live TAG_REFERENCES.-> WEB
```

## Repository layout

```
ai-data-steward/
├── .secrets/rsa_key.pem, rsa_key.pub    key-pair auth, gitignored
├── sql/
│   ├── 00_steward_meta.sql              STEWARD_META db/schemas/tag/tracking tables
│   └── 01_pii_playground.sql            PII_PLAYGROUND ground-truth schema
├── scripts/
│   ├── verify_snowflake_features.py     go/no-go: COMMENT ON / CREATE TAG really work
│   ├── seed_pii_playground.py           hardcoded, obviously-fake PII data
│   ├── run_steward.py                   CLI entrypoint, stage-based, resumable
│   └── run_web.py
├── steward/
│   ├── introspect.py                    INFORMATION_SCHEMA crawl + safe sampling
│   ├── ollama_client.py                 raw HTTP, JSON Schema format, bounded retry
│   ├── schemas.py                       the 3 JSON Schema dicts
│   ├── prompts.py                       prompt builders, incl. per-column PII prompt
│   ├── glossary.py / pii.py             generation orchestration
│   ├── sql_examples.py                  generate -> EXPLAIN -> execute -> retry
│   ├── owner.py                         ACCESS_HISTORY query + attribution
│   ├── catalog_writeback.py             COMMENT ON / SET+UNSET TAG / STEWARD_META upserts
│   └── sql_utils.py                     shared .sql-file statement splitter
├── web/app.py + templates/              Flask: /, /table/<db>/<schema>/<table>, /pii, /healthz
├── tests/                                60 pure-unit tests, no live dependency
│   └── integration/                     27 tests (26 pass + 1 documented xfail),
│                                          real Snowflake + real Ollama, not run in CI
└── .github/workflows/ci.yml             pure-unit only, no secrets
```

## What's proven live, right now

A full run against all 4 target databases, real output pasted verbatim:

```
$ python scripts/verify_snowflake_features.py
  OK: COMMENT ON round-tripped correctly
  OK: PII_CATEGORY tag exists
All Snowflake feature checks passed. Safe to proceed.

$ python scripts/run_steward.py
=== Stage: introspect (GARDEN_PLANTS, LIBRARY_CARD_CATALOG, SOCIAL_MEDIA_FLOODGATES, PII_PLAYGROUND) ===
  15 table(s), 48 column(s) profiled -> artifacts/catalog_snapshot.json
=== Stage: glossary ===
  15/15 table(s) got a generated description
=== Stage: pii ===
  15/15 table(s) classified
=== Stage: sql_examples ===
  13/15 SQL example(s) validated against real Snowflake
=== Stage: owner ===
  11 owner recommendation(s) computed
=== Stage: writeback ===
  Wrote back 15 table(s), 9 PII column(s) tagged
```

**The write-back actually landed in Snowflake's own metadata**, not just
`STEWARD_META` -- read back independently:

```
$ SELECT comment FROM LIBRARY_CARD_CATALOG.INFORMATION_SCHEMA.TABLES WHERE table_name='AUTHOR';
"This table stores biographical information about authors associated with the library system..."

$ SELECT * FROM TABLE(LIBRARY_CARD_CATALOG.INFORMATION_SCHEMA.TAG_REFERENCES_ALL_COLUMNS(
    '"LIBRARY_CARD_CATALOG"."PUBLIC"."AUTHOR"', 'table'));
STEWARD_META | TAGS | PII_CATEGORY | NAME | COLUMN | LIBRARY_CARD_CATALOG | PUBLIC | AUTHOR | FIRST_NAME | ...
```

**PII detection against the real, pre-existing `AUTHOR` table**
(`LIBRARY_CARD_CATALOG`, not self-authored) correctly identified
`FIRST_NAME`/`LAST_NAME` as `NAME`, and even correctly traced PII into a
`VARIANT` JSON blob column (`RAW_AUTHOR` in `AUTHOR_INGEST_JSON`) by
reading the embedded field names in the sample values, not just the
(uninformative) outer column name.

**Two real SQL hallucinations, caught by validation, not shipped**:

```
LIBRARY_CARD_CATALOG.PUBLIC.BOOK:
  SELECT YEAR(DATEADD('year', 0, TO_DATE(CAST(TITLE AS VARCHAR))) - ...) FROM BOOK
  EXPLAIN failed: Function EXTRACT does not support NUMBER(9,0) argument type
  (the model tried to parse a book TITLE column as a date -- caught, not written back)

SOCIAL_MEDIA_FLOODGATES.PUBLIC.TWEET_INGEST:
  SELECT ... JSON_VALUE(t.RAW_STATUS, '$.created_at') ... FROM TWEET_INGEST
  EXPLAIN failed: Unknown function JSON_VALUE.
  (JSON_VALUE isn't a real Snowflake function -- caught, not written back)
```

**87 tests**: 60 pure-unit (no live dependency, run in CI), 27 integration
(26 pass + 1 documented `xfail`) against real Snowflake + real Ollama, run
locally:

```
$ pytest tests/ -v --ignore=tests/integration
============================== 60 passed in 0.18s ==============================

$ pytest tests/integration/ -v -m integration
============= 26 passed, 1 xfailed, 1 warning in 98.10s (0:01:38) ==============
```

## Real bugs found building this

1. **Cortex is blanket-disabled on trial accounts** -- see "Why Ollama,
   not Cortex" above. Not a bug in this project's code, but the single
   fact that most shaped the whole architecture.
2. **A naive `.sql`-file statement splitter silently dropped the first
   real statement in every file.** Checking "does this semicolon-split
   chunk start with `--`" to skip comments failed because each file
   opens with a multi-line comment block immediately followed by the
   first DDL statement in the *same* chunk (no semicolon between them)
   -- the combined chunk starts with `--` even though it also contains
   real SQL. `CREATE DATABASE IF NOT EXISTS STEWARD_META` never ran; the
   next statement failed with `Database 'STEWARD_META' does not exist`.
   Fixed in `steward/sql_utils.py` by stripping full comment *lines*
   first, then splitting on semicolons -- never checking whether a whole
   chunk starts with `--`.
3. **`QUERY_TAG` isn't a column on `ACCESS_HISTORY`.** Confirmed via
   `DESCRIBE TABLE` (it has `QUERY_ID`, `USER_NAME`, `BASE_OBJECTS_ACCESSED`,
   etc., no `QUERY_TAG`) -- it only exists on `QUERY_HISTORY`. The first
   version of the owner-attribution query referenced `ah.query_tag`
   directly and failed with `invalid identifier 'AH.QUERY_TAG'` against
   real Snowflake. Fixed by joining `ACCESS_HISTORY` to `QUERY_HISTORY`
   on `query_id`.
4. **`SHOW DATABASES`' comment column isn't at the position it looks
   like it should be.** The verification script originally read
   `row[5]` expecting the comment and got `'ACCOUNTADMIN'` (the owner
   column) instead. Fixed by reading `cursor.description` for the
   column's actual name and index rather than a guessed position --
   can't silently break again if Snowflake ever reorders the columns.
5. **Batching all of a table's columns into one PII-classification call
   caused the model to misassign a category to the wrong column_name.**
   At 10 columns per call, even with `temperature=0`, `FULL_NAME` (an
   unambiguous `NAME` column) came back labeled `EMAIL`. Isolated,
   single-column calls with the same model got every unambiguous column
   right. Fixed by switching `steward/pii.py` to one Ollama call per
   column -- more round-trips, but Ollama is free and local, and PII
   correctness is worth more than call count.
6. **A column reclassified from PII back to `NOT_PII` across runs kept
   its stale tag in Snowflake forever.** `catalog_writeback.py` only
   ever called `apply_pii_tag()`, never an unset -- so a column's *live*
   Snowflake tag could silently disagree with its own current row in
   `COLUMN_METADATA`. Caught by literally looking at the web UI (a live
   `TAG_REFERENCES_ALL_COLUMNS` query next to the tracking-table value,
   side by side, disagreeing). Fixed by adding `unset_pii_tag()`
   (verified live: `UNSET TAG` on a column that never had the tag set
   is a safe no-op) and calling it whenever a column classifies as
   `NOT_PII`.
7. **One classification remains genuinely wrong, documented as an
   `xfail`, not hidden**: `REF_CODE` (`PII_PLAYGROUND.CUSTOMER_PROFILE`'s
   deliberately tricky, SSN-shaped column) classifies as `PHONE` instead
   of `NATIONAL_ID` -- the model recognizes it as *some* kind of
   structured identifier but picks the wrong specific category among
   plausible ones. A real, honest limit of a free local model, not
   something forced to pass.

## Design principles

- **Never let the LLM invent a fact it has no grounds for.** An owner
  recommendation comes from real `ACCESS_HISTORY` attribution, never an
  LLM guessing a person's name. A row that fails generation after all
  retries is skipped, never replaced with a fabricated placeholder.
- **Write back into the platform's own metadata, not a side database.**
  `COMMENT ON` and `CREATE TAG` are visible in Snowsight, `SHOW TABLES`,
  and any tool that already reads Snowflake's native metadata -- not
  something only this project's own UI can see.
- **Validate generated SQL against the real thing, don't trust the LLM.**
  Two real hallucinations were caught this way during the one full run
  documented above, not hypothetically.
- **Honest validation over simulated success.** Every claim in this
  README is backed by output pasted from an actual run, including the
  ones that show a failure (the two unvalidated SQL examples, the one
  `xfail`).

## Engineering decisions & tradeoffs

**Why a TAG for PII category but a tracking table for everything else?**
A Snowflake tag value is a short, `ALLOWED_VALUES`-constrained string --
exactly right for a governance classification, and the natural on-ramp
to masking policies later. It's the wrong shape for confidence scores,
free-text reasoning, or generated SQL, so those live in
`STEWARD_META.CATALOG.*` tracking tables instead.

**Why CLI orchestration (`scripts/run_steward.py`), not Airflow +
docker-compose** (the shape the last two portfolio projects used)?
Those orchestrate a real multi-container local system docker-compose
stands up and Airflow schedules. Here there's nothing to stand up --
Snowflake is a remote, always-on account, and Ollama is a host-local
daemon [langgraph-agent](https://github.com/shaifalisingh/langgraph-agent)
already documented as not meaningfully containerizable
(`host.docker.internal` plumbing for no benefit). Wrapping one
sequential pipeline in Airflow just to have Airflow present would be
exactly the kind of undermining-the-point choice this portfolio avoids.
Every stage is already an independent function -- promoting to
Airflow's `PythonOperator` later would be a small, honest lift if this
needed scheduling (see Future work).

**Why `query_tag`-filtered `ACCESS_HISTORY`?** Every connection this
project opens sets `QUERY_TAG='ai_data_steward'`
(`steward/snowflake_client.py`). Without filtering that tag back out in
`owner.py`, this project's own introspection/validation queries from
earlier stages would get logged into `ACCESS_HISTORY` themselves and
inflate the one trial user's own access count before attribution even
runs -- a real, concrete self-pollution risk, not hand-waved.

**Why does the PII prompt ask about value *format*, not just the column
name?** `REF_CODE` and `LAST_LOGIN_IP` in `PII_PLAYGROUND` are
deliberately named generically -- the point is testing whether the
model reasons from the actual sample values (does `912-34-5678` look
like a national ID?) rather than pattern-matching the column name alone.

## Known limitations (being upfront, not hiding them)

- **PII classification isn't perfect.** See "Real bugs found" #7 --
  `REF_CODE` is a documented, honest `xfail`, not silently passing.
- **This is a single-user trial account**, so owner recommendation's
  "most frequent accessor" trivially resolves to that one user for
  every table. The mechanism (real `ACCESS_HISTORY`, real `user_name`
  attribution, never an invented name) is what matters for a real
  multi-analyst account -- the demo output can't be illustrative of
  that at this account's actual scale.
- **`SNOWFLAKE.ACCOUNT_USAGE` views have real ingestion latency** (up to
  ~3 hours) -- very recent activity may not appear in owner
  recommendations yet.
- **`SNOWFLAKE_SAMPLE_DATA`, `DEMO_DB`, and `UTIL_DB` are excluded from
  the default target database list by design**, not oversight --
  `SNOWFLAKE_SAMPLE_DATA` is a large shared TPC-H/TPC-DS database, not
  this account's own data, and `DEMO_DB`/`UTIL_DB`'s contents weren't
  verified worth the extra LLM-call volume for this portfolio's scope.
- **The static SQL guard is real defense-in-depth, not a full SQL
  parser** -- this trial account only has `ACCOUNTADMIN` available (no
  scoped read-only role to fall back on), so a regex-based
  keyword/prefix check is what's actually protecting against a
  hallucinated destructive query here, not the role.
- **No `GRANT OWNERSHIP` anywhere.** "Recommended owner" is metadata in
  a tracking table, never a real Snowflake privilege transfer.
- **CI covers only the pure-unit logic** (JSON schema validation, retry
  logic, prompt construction, SQL escaping/guard, owner tie-break,
  identifier safety). Live Snowflake credentials can't be held safely
  as secrets in a public repo, and a multi-GB local Ollama model can't
  run on a GitHub-hosted runner -- same category of limitation as
  [client-onboarding-automation](https://github.com/shaifalisingh/client-onboarding-automation)'s
  un-applied Databricks stage, and the same CI-scoping precedent as
  langgraph-agent (which also can't run its local model in CI).

## Future work

- A `BETWEEN`-shaped or numeric-range CHECK-style validation isn't
  applicable here, but a confidence-threshold gate (e.g. auto-write-back
  only above 0.8, flag lower-confidence classifications for human
  review) would be a natural next step for PII specifically.
- Promote `scripts/run_steward.py`'s stage functions to Airflow
  `PythonOperator`s if this ever needed scheduling -- see "Why CLI
  orchestration" above for why that's a small lift, deliberately not
  done now.
- A confidence-weighted retry for `sql_examples.py`: currently one
  corrective retry regardless of how the first attempt failed; feeding
  back *which* column names actually exist (not just the error text)
  earlier might reduce the two-hallucination rate seen in the full run.
- Point this at a real multi-analyst Snowflake account to see owner
  recommendation actually differentiate between users, instead of the
  single-trial-user case documented above.

## Running it yourself

```bash
python -m venv .venv && .venv/bin/pip install -r requirements.txt

# Real local Ollama required: https://ollama.com, then `ollama pull gemma4`
ollama serve &

# Real Snowflake trial account required, key-pair auth --
# see .env.example for the exact env vars, .secrets/ for where the key goes
cp .env.example .env  # then fill in your own account/user

export PYTHONPATH=.
python scripts/verify_snowflake_features.py   # go/no-go gate
python scripts/run_steward.py                 # full pipeline, ~2 min for 15 tables
python scripts/run_web.py                     # http://localhost:5050

# Tests
pytest tests/ -v --ignore=tests/integration    # pure-unit, no live dependency
pytest tests/integration/ -v -m integration    # real Snowflake + real Ollama
```

`--stage <name>` runs one stage in isolation (`verify`, `introspect`,
`seed`, `glossary`, `pii`, `sql_examples`, `owner`, `writeback`), resuming
from `artifacts/catalog_snapshot.json` and the per-stage result caches --
useful for iterating on one stage (e.g. prompt tuning for `pii`) without
re-running the whole pipeline. `--dry-run` generates and validates
everything but skips writing back to Snowflake.
