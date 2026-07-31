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
