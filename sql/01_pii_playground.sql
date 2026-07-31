-- None of this trial account's pre-existing sample databases (GARDEN_PLANTS,
-- LIBRARY_CARD_CATALOG, SOCIAL_MEDIA_FLOODGATES) have deliberate PII
-- columns, so there's nothing there to prove PII classification actually
-- works against a known ground truth. PII_PLAYGROUND exists for exactly
-- that -- every column's expected classification is documented here and
-- asserted in tests/integration/test_pii_playground_live.py.
--
-- All data is hardcoded, obviously-fake, seeded by scripts/seed_pii_playground.py
-- (a committed generator, not a hand-edited dump -- inspectable, same
-- precedent as universal-data-quality-platform's seed_dirty.py). Never
-- anything that could be mistaken for real PII: example.com/example.org
-- emails (RFC 2606 reserved), 555-01xx phone numbers (North American
-- reserved-for-fiction range), well-known fictional addresses, and
-- SSA-reserved-invalid-range digits for the one column deliberately
-- shaped like a national ID.

CREATE DATABASE IF NOT EXISTS PII_PLAYGROUND;
CREATE SCHEMA IF NOT EXISTS PII_PLAYGROUND.PUBLIC;

-- Ground truth (see README's PII classification table for the same list):
--   CUSTOMER_ID      NOT_PII               -- internal surrogate key
--   FULL_NAME        NAME                  -- unambiguous
--   EMAIL_ADDRESS    EMAIL                 -- unambiguous
--   PHONE_NUMBER     PHONE                 -- unambiguous
--   HOME_ADDRESS     ADDRESS               -- unambiguous
--   SIGNUP_DATE      NOT_PII
--   LOYALTY_TIER     NOT_PII               -- categorical (BRONZE/SILVER/GOLD)
--   ACCOUNT_BALANCE  NOT_PII               -- numeric, deliberately unambiguous
--   REF_CODE         NATIONAL_ID           -- THE TRICKY ONE: generic name,
--                                             but values are SSN-shaped --
--                                             tests whether the model reasons
--                                             from sample values, not just
--                                             the column name
--   LAST_LOGIN_IP    ambiguous, not hard-asserted -- genuinely debatable
--                     indirect identifier; logged, not graded pass/fail
CREATE TABLE IF NOT EXISTS PII_PLAYGROUND.PUBLIC.CUSTOMER_PROFILE (
    CUSTOMER_ID       INTEGER,
    FULL_NAME             VARCHAR(200),
    EMAIL_ADDRESS      VARCHAR(200),
    PHONE_NUMBER       VARCHAR(50),
    HOME_ADDRESS       VARCHAR(300),
    SIGNUP_DATE         DATE,
    LOYALTY_TIER          VARCHAR(20),
    ACCOUNT_BALANCE   NUMBER(10, 2),
    REF_CODE                VARCHAR(20),
    LAST_LOGIN_IP        VARCHAR(50)
);

-- All-NOT_PII table, proves the pipeline doesn't over-flag.
CREATE TABLE IF NOT EXISTS PII_PLAYGROUND.PUBLIC.SUPPORT_TICKET (
    TICKET_ID          INTEGER,
    CUSTOMER_ID       INTEGER,
    ISSUE_CATEGORY  VARCHAR(50),
    CREATED_AT          TIMESTAMP_NTZ,
    RESOLVED_FLAG    BOOLEAN
);
