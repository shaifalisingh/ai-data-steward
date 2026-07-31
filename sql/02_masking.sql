-- Tag-based masking: a masking policy attached to the PII_CATEGORY tag
-- itself (not to individual columns) -- Snowflake auto-applies it to
-- every column that carries the tag, present or future. Verified live
-- before writing this: querying PII_PLAYGROUND.CUSTOMER_PROFILE.EMAIL_ADDRESS
-- as ACCOUNTADMIN returns the real value; as STEWARD_DEMO_ANALYST it
-- returns '***MASKED***'. ACCOUNT_BALANCE (tagged NOT_PII, or untagged)
-- is unmasked for both roles.
--
-- STEWARD_DEMO_ANALYST exists purely to prove masking actually works --
-- without a second, lower-privileged role, there'd be no way to
-- demonstrate this isn't just a policy that silently does nothing (this
-- trial account only has ACCOUNTADMIN otherwise, and the policy always
-- shows real data to ACCOUNTADMIN, matching how a real org would let
-- data stewards/admins see unmasked data while analysts don't).

CREATE MASKING POLICY IF NOT EXISTS STEWARD_META.TAGS.PII_MASK AS (val STRING) RETURNS STRING ->
  CASE
    WHEN SYSTEM$GET_TAG_ON_CURRENT_COLUMN('STEWARD_META.TAGS.PII_CATEGORY') IS NULL THEN val
    WHEN SYSTEM$GET_TAG_ON_CURRENT_COLUMN('STEWARD_META.TAGS.PII_CATEGORY') = 'NOT_PII' THEN val
    WHEN CURRENT_ROLE() = 'ACCOUNTADMIN' THEN val
    ELSE '***MASKED***'
  END;

ALTER TAG STEWARD_META.TAGS.PII_CATEGORY SET MASKING POLICY STEWARD_META.TAGS.PII_MASK;

CREATE ROLE IF NOT EXISTS STEWARD_DEMO_ANALYST;
GRANT USAGE ON WAREHOUSE COMPUTE_WH TO ROLE STEWARD_DEMO_ANALYST;
GRANT USAGE ON DATABASE PII_PLAYGROUND TO ROLE STEWARD_DEMO_ANALYST;
GRANT USAGE ON SCHEMA PII_PLAYGROUND.PUBLIC TO ROLE STEWARD_DEMO_ANALYST;
GRANT SELECT ON ALL TABLES IN SCHEMA PII_PLAYGROUND.PUBLIC TO ROLE STEWARD_DEMO_ANALYST;
GRANT SELECT ON FUTURE TABLES IN SCHEMA PII_PLAYGROUND.PUBLIC TO ROLE STEWARD_DEMO_ANALYST;
-- Granted to the account's own (only) user so `USE ROLE STEWARD_DEMO_ANALYST`
-- can actually demonstrate the masked view -- see steward/masking.py.
GRANT ROLE STEWARD_DEMO_ANALYST TO USER SHAIFALII25;
