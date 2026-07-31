-- STEWARD_META: everything this project owns and writes to. Two schemas --
-- TAGS for Snowflake's native governance tag objects, CATALOG for the
-- tracking tables holding everything a short, ALLOWED_VALUES-constrained
-- tag value can't (confidence scores, free-text reasoning, generated SQL).
--
-- The PII_CATEGORY tag's ALLOWED_VALUES list is the canonical PII enum --
-- it MUST stay in sync with steward/schemas.py's PII_CATEGORIES list by
-- hand. There's no single source of truth across SQL and Python here;
-- both are documented to reference each other.

CREATE DATABASE IF NOT EXISTS STEWARD_META;
CREATE SCHEMA IF NOT EXISTS STEWARD_META.TAGS;
CREATE SCHEMA IF NOT EXISTS STEWARD_META.CATALOG;

CREATE TAG IF NOT EXISTS STEWARD_META.TAGS.PII_CATEGORY
  ALLOWED_VALUES 'NAME', 'EMAIL', 'PHONE', 'ADDRESS', 'NATIONAL_ID', 'FINANCIAL',
                 'DEVICE_OR_NETWORK_ID', 'DATE_OF_BIRTH', 'OTHER_DIRECT_IDENTIFIER',
                 'INDIRECT_IDENTIFIER', 'NOT_PII'
  COMMENT = 'PII classification applied to columns by ai-data-steward. See steward/schemas.py PII_CATEGORIES for the canonical enum.';

CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.TABLE_METADATA (
    database_name         STRING NOT NULL,
    schema_name            STRING NOT NULL,
    table_name              STRING NOT NULL,
    business_description STRING,
    likely_domain           STRING,
    generated_at             TIMESTAMP_NTZ NOT NULL,
    generation_model      STRING NOT NULL
);

CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.COLUMN_METADATA (
    database_name  STRING NOT NULL,
    schema_name     STRING NOT NULL,
    table_name       STRING NOT NULL,
    column_name    STRING NOT NULL,
    description       STRING,
    pii_category     STRING,
    pii_confidence FLOAT,
    pii_reasoning   STRING,
    generated_at      TIMESTAMP_NTZ NOT NULL,
    generation_model STRING NOT NULL
);

CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.OWNER_RECOMMENDATIONS (
    database_name                 STRING NOT NULL,
    schema_name                    STRING NOT NULL,
    table_name                      STRING NOT NULL,
    recommended_owner          STRING,
    access_count_90d             NUMBER,
    distinct_queries_90d        NUMBER,
    total_distinct_users_90d NUMBER,
    caveat                              STRING,
    computed_at                     TIMESTAMP_NTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.SQL_EXAMPLES (
    database_name       STRING NOT NULL,
    schema_name          STRING NOT NULL,
    table_name            STRING NOT NULL,
    sql_text                  STRING,
    explanation             STRING,
    validated                 BOOLEAN NOT NULL,
    validation_error    STRING,
    generated_at           TIMESTAMP_NTZ NOT NULL
);

-- A PII classification below REVIEW_CONFIDENCE_THRESHOLD (steward/config.py)
-- sits here as PENDING instead of being written straight to COMMENT/TAG --
-- see steward/review_queue.py. Genuinely stateful, NOT delete-then-insert
-- like the tables above: a PENDING row must survive across pipeline runs
-- until a human actually reviews it.
CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.REVIEW_QUEUE (
    id                    STRING NOT NULL,
    database_name       STRING NOT NULL,
    schema_name          STRING NOT NULL,
    table_name            STRING NOT NULL,
    column_name         STRING NOT NULL,
    proposed_category STRING NOT NULL,
    confidence            FLOAT,
    reasoning               STRING,
    status                    STRING NOT NULL DEFAULT 'PENDING',
    reviewed_by            STRING,
    reviewed_at            TIMESTAMP_NTZ,
    created_at              TIMESTAMP_NTZ NOT NULL
);

-- A weighted composite of real signals the pipeline already computes --
-- see steward/readiness.py. Recomputed fresh every run (DELETE+INSERT,
-- like TABLE_METADATA), unlike REVIEW_QUEUE which must persist.
CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.READINESS_SCORES (
    database_name    STRING NOT NULL,
    schema_name       STRING NOT NULL,
    table_name         STRING NOT NULL,
    has_description BOOLEAN NOT NULL,
    pii_coverage       FLOAT NOT NULL,
    has_owner            BOOLEAN NOT NULL,
    sql_validated      BOOLEAN NOT NULL,
    readiness_score  FLOAT NOT NULL,
    computed_at         TIMESTAMP_NTZ NOT NULL
);

CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.TABLE_EMBEDDINGS (
    database_name STRING NOT NULL,
    schema_name    STRING NOT NULL,
    table_name      STRING NOT NULL,
    embedded_text STRING NOT NULL,
    embedding       VECTOR(FLOAT, 768),
    model             STRING NOT NULL,
    computed_at    TIMESTAMP_NTZ NOT NULL
);

-- Every actual write to Snowflake's own metadata (a COMMENT, a SET/UNSET
-- TAG), whether auto-approved (confidence >= threshold) or human-approved
-- via the review queue -- append-only, never modified after the fact.
CREATE TABLE IF NOT EXISTS STEWARD_META.CATALOG.AUDIT_LOG (
    id            STRING NOT NULL,
    action        STRING NOT NULL,
    database_name STRING,
    schema_name    STRING,
    table_name      STRING,
    column_name   STRING,
    detail            STRING,
    actor             STRING NOT NULL,
    occurred_at    TIMESTAMP_NTZ NOT NULL
);
