"""Real masking policy, real role, real proof that masked vs unmasked
data actually differs -- not just that the DDL didn't error."""
from steward.masking import apply_masking_policy, demonstrate_masking


def test_masking_policy_applies_and_role_switch_changes_results(conn):
    apply_masking_policy(conn)
    result = demonstrate_masking(conn, "PII_PLAYGROUND", "PUBLIC", "CUSTOMER_PROFILE", ["EMAIL_ADDRESS", "ACCOUNT_BALANCE"])

    admin_emails = [row[0] for row in result["as_accountadmin"]]
    analyst_emails = [row[0] for row in result["as_steward_demo_analyst"]]
    assert all("@" in e for e in admin_emails)  # ACCOUNTADMIN sees real emails
    assert all(e == "***MASKED***" for e in analyst_emails)  # analyst sees masked

    admin_balances = [row[1] for row in result["as_accountadmin"]]
    analyst_balances = [row[1] for row in result["as_steward_demo_analyst"]]
    assert admin_balances == analyst_balances  # NOT_PII column identical for both roles
