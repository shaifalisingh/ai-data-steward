"""
Owner recommendation from SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY -- real
attribution by user_name, never an LLM guessing a person's name. Verified
live before this was written: the exact query below returns real per-table
access counts on this account today.

The QUERY_TAG filter is load-bearing, not decorative: snowflake_client.py
sets QUERY_TAG='ai_data_steward' on every connection this project opens,
and this module filters that tag out -- without it, Steward's own
introspection/validation queries from earlier stages would get logged
into ACCESS_HISTORY themselves and inflate the one trial user's own access
count before attribution even runs.

Real bug found writing this: QUERY_TAG is NOT a column on ACCESS_HISTORY
(confirmed via DESCRIBE TABLE -- ACCESS_HISTORY has QUERY_ID, USER_NAME,
BASE_OBJECTS_ACCESSED, etc., no QUERY_TAG) -- it only exists on
QUERY_HISTORY. The first version of this query referenced ah.query_tag
directly and failed with "invalid identifier 'AH.QUERY_TAG'" against real
Snowflake. Fixed by joining ACCESS_HISTORY to QUERY_HISTORY on query_id.

Honest, unavoidable caveat: this is a single-user trial account, so "most
frequent accessor" trivially resolves to that one user for every table.
The mechanism (real ACCESS_HISTORY, real user_name attribution) is what
matters for a real multi-analyst account -- the demo output can't be
illustrative of that at this account's actual scale. Also note:
ACCOUNT_USAGE views have real ingestion latency (up to ~3h), so very
recent activity may not appear yet.
"""
from collections import defaultdict

from steward.config import QUERY_TAG
from steward.models import OwnerRecommendation

LOOKBACK_DAYS = 90

SINGLE_USER_CAVEAT = (
    "This is a single-user trial account -- the mechanism (real ACCESS_HISTORY "
    "attribution) is genuine, but with one real user, 'most frequent accessor' "
    "trivially resolves to that same user for every table. Meaningful on a "
    "real multi-analyst account, not illustrative at this account's scale."
)

_ACCESS_QUERY = f"""
SELECT
  f.value:"objectName"::string AS object_name,
  ah.user_name,
  COUNT(*) AS access_count,
  COUNT(DISTINCT ah.query_id) AS distinct_queries
FROM SNOWFLAKE.ACCOUNT_USAGE.ACCESS_HISTORY ah
JOIN SNOWFLAKE.ACCOUNT_USAGE.QUERY_HISTORY qh ON qh.query_id = ah.query_id,
     LATERAL FLATTEN(input => ah.base_objects_accessed) f
WHERE f.value:"objectDomain"::string = 'Table'
  AND ah.query_start_time >= DATEADD('day', -{LOOKBACK_DAYS}, CURRENT_TIMESTAMP())
  AND (qh.query_tag IS NULL OR qh.query_tag != '{QUERY_TAG}')
GROUP BY object_name, ah.user_name
ORDER BY object_name, access_count DESC
"""


def _pick_top_user(rows: list[tuple[str, int, int]]) -> tuple[str, int, int]:
    """rows: [(user_name, access_count, distinct_queries), ...] for one
    object. Tie-break: alphabetical on user_name, deterministic."""
    return sorted(rows, key=lambda r: (-r[1], r[0]))[0]


def compute_owner_recommendations(conn) -> list[OwnerRecommendation]:
    cur = conn.cursor()
    cur.execute(_ACCESS_QUERY)
    rows = cur.fetchall()
    cur.close()

    by_object: dict[str, list[tuple[str, int, int]]] = defaultdict(list)
    for object_name, user_name, access_count, distinct_queries in rows:
        by_object[object_name].append((user_name, access_count, distinct_queries))

    recommendations = []
    for object_name, user_rows in by_object.items():
        parts = object_name.replace('"', "").split(".")
        if len(parts) != 3:
            continue  # unexpected shape, skip rather than guess
        database_name, schema_name, table_name = parts

        top_user, access_count, distinct_queries = _pick_top_user(user_rows)
        recommendations.append(OwnerRecommendation(
            database_name=database_name, schema_name=schema_name, table_name=table_name,
            recommended_owner=top_user, access_count_90d=access_count,
            distinct_queries_90d=distinct_queries, total_distinct_users_90d=len(user_rows),
            caveat=SINGLE_USER_CAVEAT if len(user_rows) == 1 else "",
        ))
    return recommendations
