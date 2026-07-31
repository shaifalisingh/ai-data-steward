"""
Applies sql/01_pii_playground.sql then seeds hardcoded, obviously-fake
data. Committed as a generator script, not a hand-edited dump -- same
precedent as universal-data-quality-platform's seed_dirty.py: how each
row was produced is inspectable here, not opaque in a data file.

Fake-data discipline, deliberate: example.com/example.org emails (RFC 2606
reserved), 555-01xx phone numbers (North American reserved-for-fiction
range), well-known fictional addresses, SSA-reserved-invalid-range digits
(900-999 area numbers were never allocated) for REF_CODE, and
TEST-NET-1 (192.0.2.0/24, RFC 5737 reserved for documentation) for
LAST_LOGIN_IP. Never anything that could be mistaken for real PII.

Idempotent: TRUNCATE then INSERT, safe to re-run.
"""
from steward.snowflake_client import connect
from steward.sql_utils import apply_sql_file

CUSTOMERS = [
    # (customer_id, full_name, email, phone, address, signup_date, loyalty_tier, balance, ref_code, last_login_ip)
    (1, "Alice Nguyen", "alice.nguyen@example.com", "555-0101", "742 Evergreen Terrace, Springfield, IL 62704", "2024-01-15", "GOLD", 452.10, "912-34-5678", "192.0.2.10"),
    (2, "Bob Chen", "bob.chen@example.org", "555-0102", "1 Fake Street, Anytown, ST 00000", "2024-02-20", "SILVER", 120.00, "913-45-6789", "192.0.2.11"),
    (3, "Carla Diaz", "carla.diaz@example.com", "555-0103", "221B Baker Street, London", "2024-03-05", "BRONZE", 0.00, "914-56-7890", "192.0.2.12"),
    (4, "Dev Patel", "dev.patel@example.org", "555-0104", "4 Privet Drive, Little Whinging, Surrey", "2024-04-11", "GOLD", 980.50, "915-67-8901", "192.0.2.13"),
    (5, "Elena Rossi", "elena.rossi@example.com", "555-0105", "10 Downing St, London", "2024-05-30", "SILVER", 305.25, "916-78-9012", "192.0.2.14"),
    (6, "Farid Haidari", "farid.haidari@example.org", "555-0106", "742 Evergreen Terrace, Springfield, IL 62704", "2024-06-01", "BRONZE", 15.00, "917-89-0123", "192.0.2.15"),
    (7, "Grace Kim", "grace.kim@example.com", "555-0107", "1 Fake Street, Anytown, ST 00000", "2024-07-14", "GOLD", 1200.00, "918-90-1234", "192.0.2.16"),
    (8, "Hassan Ali", "hassan.ali@example.org", "555-0108", "221B Baker Street, London", "2024-08-22", "SILVER", 88.40, "919-01-2345", "192.0.2.17"),
    (9, "Ines Costa", "ines.costa@example.com", "555-0109", "4 Privet Drive, Little Whinging, Surrey", "2024-09-09", "BRONZE", 0.00, "920-12-3456", "192.0.2.18"),
    (10, "Jamal Brooks", "jamal.brooks@example.org", "555-0110", "10 Downing St, London", "2024-10-19", "GOLD", 640.75, "921-23-4567", "192.0.2.19"),
]

TICKETS = [
    # (ticket_id, customer_id, issue_category, created_at, resolved_flag)
    (1, 1, "BILLING", "2025-01-05 10:00:00", True),
    (2, 2, "SHIPPING", "2025-01-06 11:30:00", True),
    (3, 3, "TECHNICAL", "2025-01-10 09:15:00", False),
    (4, 4, "BILLING", "2025-01-12 14:45:00", True),
    (5, 5, "ACCOUNT", "2025-01-15 16:20:00", False),
    (6, 6, "TECHNICAL", "2025-01-18 08:05:00", True),
    (7, 7, "SHIPPING", "2025-01-20 13:10:00", True),
    (8, 8, "ACCOUNT", "2025-01-22 17:40:00", False),
    (9, 9, "BILLING", "2025-01-25 12:00:00", True),
    (10, 10, "TECHNICAL", "2025-01-28 15:55:00", False),
]


def seed(conn) -> None:
    cur = conn.cursor()
    try:
        cur.execute("TRUNCATE TABLE IF EXISTS PII_PLAYGROUND.PUBLIC.CUSTOMER_PROFILE")
        cur.executemany(
            "INSERT INTO PII_PLAYGROUND.PUBLIC.CUSTOMER_PROFILE "
            "(CUSTOMER_ID, FULL_NAME, EMAIL_ADDRESS, PHONE_NUMBER, HOME_ADDRESS, SIGNUP_DATE, "
            "LOYALTY_TIER, ACCOUNT_BALANCE, REF_CODE, LAST_LOGIN_IP) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            CUSTOMERS,
        )
        cur.execute("TRUNCATE TABLE IF EXISTS PII_PLAYGROUND.PUBLIC.SUPPORT_TICKET")
        cur.executemany(
            "INSERT INTO PII_PLAYGROUND.PUBLIC.SUPPORT_TICKET "
            "(TICKET_ID, CUSTOMER_ID, ISSUE_CATEGORY, CREATED_AT, RESOLVED_FLAG) "
            "VALUES (%s, %s, %s, %s, %s)",
            TICKETS,
        )
        conn.commit()
    finally:
        cur.close()


def main():
    conn = connect()
    try:
        print("Applying sql/01_pii_playground.sql ...")
        for line in apply_sql_file(conn, "sql/01_pii_playground.sql"):
            print(f"  OK: {line}")
        print(f"\nSeeding {len(CUSTOMERS)} customers and {len(TICKETS)} tickets ...")
        seed(conn)
        print("Done.")
    finally:
        conn.close()


if __name__ == "__main__":
    main()
