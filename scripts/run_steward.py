"""
CLI entrypoint: verify_snowflake_features -> introspect -> seed_pii_playground
  -> generate_glossary -> classify_pii -> generate_sql_examples
  -> compute_owner_recommendations -> writeback -> print run summary

--stage <name> runs one stage, resuming from artifacts/catalog_snapshot.json
(so generation/writeback stages don't need to re-hit Snowflake for
introspection every time). --dry-run generates and validates everything
but skips writeback. --databases overrides the target database list.

Why one sequential CLI script, not Airflow + docker-compose (the shape
the last two portfolio projects used): see README "Why CLI orchestration,
not Airflow/docker-compose" -- there's no multi-container local system to
stand up here (Snowflake is remote and always-on, Ollama is a host-local
daemon langgraph-agent already documented as not meaningfully
containerizable). Every stage below is already an independent function,
so promoting to Airflow's PythonOperator later would be a small, honest
lift if this needed scheduling.
"""
import argparse
import json
import os
import sys
from dataclasses import asdict

from steward import catalog_writeback as cw
from steward import owner as owner_mod
from steward import review_queue
from steward import sql_examples as sql_examples_mod
from steward.config import REVIEW_CONFIDENCE_THRESHOLD, artifacts_dir, ollama_model, target_databases
from steward.embeddings import embed_and_store_for_tables
from steward.glossary import generate_glossary_for_tables
from steward.introspect import crawl, load_snapshot, write_snapshot
from steward.masking import apply_masking_policy
from steward.models import GenerationResult, OwnerRecommendation, SqlExampleResult
from steward.pii import classify_pii_for_tables
from steward.readiness import compute_and_store_readiness_scores
from steward.snowflake_client import connect

STAGES = ["verify", "introspect", "seed", "glossary", "pii", "sql_examples", "owner", "writeback", "masking", "readiness", "embeddings"]


def _snapshot_path() -> str:
    return f"{artifacts_dir()}/catalog_snapshot.json"


def _generation_cache_path(name: str) -> str:
    return f"{artifacts_dir()}/{name}.json"


def _load_generation_cache(name: str) -> dict:
    """Real gap found and fixed here: earlier drafts saved
    glossary/pii results to artifacts/*.json but never loaded them back,
    so `--stage writeback` run on its own silently wrote back nothing
    (empty dicts, no error) even with a prior successful --stage pii run
    on disk. Every generation stage's cache is now loaded here whenever
    that stage wasn't part of the current invocation."""
    path = _generation_cache_path(name)
    if not os.path.exists(path):
        return {}
    with open(path) as f:
        raw = json.load(f)
    return {k: GenerationResult(**v) for k, v in raw.items()}


def _save_dataclass_list(items, name: str) -> None:
    with open(_generation_cache_path(name), "w") as f:
        json.dump([asdict(i) for i in items], f, indent=2, default=str)


def _load_dataclass_list(cls, name: str) -> list:
    path = _generation_cache_path(name)
    if not os.path.exists(path):
        return []
    with open(path) as f:
        raw = json.load(f)
    return [cls(**item) for item in raw]


def _run_verify():
    print("=== Stage: verify ===")
    from scripts.verify_snowflake_features import main as verify_main
    verify_main()


def _run_seed():
    print("=== Stage: seed (PII_PLAYGROUND) ===")
    from scripts.seed_pii_playground import main as seed_main
    seed_main()


def _run_introspect(databases: list[str]):
    print(f"=== Stage: introspect ({', '.join(databases)}) ===")
    conn = connect()
    try:
        tables = crawl(conn, databases)
    finally:
        conn.close()
    write_snapshot(tables, _snapshot_path())
    total_cols = sum(len(t.columns) for t in tables)
    print(f"  {len(tables)} table(s), {total_cols} column(s) profiled -> {_snapshot_path()}")
    return tables


def _run_glossary(tables):
    print("=== Stage: glossary ===")
    results = generate_glossary_for_tables(tables)
    n_ok = sum(1 for r in results.values() if r.success)
    print(f"  {n_ok}/{len(results)} table(s) got a generated description")
    serializable = {k: {"success": v.success, "data": v.data, "error": v.error, "attempts": v.attempts} for k, v in results.items()}
    with open(_generation_cache_path("glossary_results"), "w") as f:
        json.dump(serializable, f, indent=2)
    return results


def _run_pii(tables):
    print("=== Stage: pii ===")
    results = classify_pii_for_tables(tables)
    n_ok = sum(1 for r in results.values() if r.success)
    print(f"  {n_ok}/{len(results)} table(s) classified")
    serializable = {k: {"success": v.success, "data": v.data, "error": v.error, "attempts": v.attempts} for k, v in results.items()}
    with open(_generation_cache_path("pii_results"), "w") as f:
        json.dump(serializable, f, indent=2)
    return results


def _run_sql_examples(tables):
    print("=== Stage: sql_examples ===")
    conn = connect()
    try:
        results = sql_examples_mod.generate_and_validate_for_tables(conn, tables)
    finally:
        conn.close()
    n_validated = sum(1 for r in results if r.validated)
    print(f"  {n_validated}/{len(results)} SQL example(s) validated against real Snowflake")
    _save_dataclass_list(results, "sql_examples_results")
    return results


def _run_masking():
    print("=== Stage: masking ===")
    conn = connect()
    try:
        for line in apply_masking_policy(conn):
            print(f"  OK: {line}")
    finally:
        conn.close()


def _run_embeddings(tables, glossary_results):
    print("=== Stage: embeddings ===")
    conn = connect()
    try:
        count = embed_and_store_for_tables(conn, tables, glossary_results)
    finally:
        conn.close()
    print(f"  {count}/{len(tables)} table(s) embedded for semantic search")
    return count


def _run_owner():
    print("=== Stage: owner ===")
    conn = connect()
    try:
        recs = owner_mod.compute_owner_recommendations(conn)
    finally:
        conn.close()
    print(f"  {len(recs)} owner recommendation(s) computed")
    _save_dataclass_list(recs, "owner_results")
    return recs


def _run_writeback(tables, glossary_results, pii_results, sql_results, owner_recs):
    print("=== Stage: writeback ===")
    conn = connect()
    model = ollama_model()
    pii_columns_found = 0
    pending_review_count = 0
    try:
        for table in tables:
            g = glossary_results.get(table.qualified_name)
            if g and g.success:
                cw.write_table_comment(conn, table, g.data["business_description"])
                cw.upsert_table_metadata(conn, table, g.data["business_description"], g.data.get("likely_domain", ""), model)
                for col in g.data.get("columns", []):
                    cw.write_column_comment(conn, table, col["column_name"], col["description"])

            p = pii_results.get(table.qualified_name)
            if p and p.success:
                for c in p.data.get("classifications", []):
                    category = c["pii_category"]
                    confidence = c["confidence"]
                    if category != "NOT_PII" and confidence >= REVIEW_CONFIDENCE_THRESHOLD:
                        pii_columns_found += 1
                        cw.apply_pii_tag(conn, table, c["column_name"], category)
                        cw.write_audit_log(
                            conn, "PII_TAG_APPLIED", table, c["column_name"],
                            f"Auto-applied: {category}", f"auto:confidence={confidence:.2f}",
                        )
                    elif category != "NOT_PII":
                        # Below REVIEW_CONFIDENCE_THRESHOLD -- goes to the
                        # review queue instead of straight to Snowflake's
                        # metadata. See steward/review_queue.py.
                        review_queue.enqueue_for_review(conn, table, c["column_name"], category, confidence, c["reasoning"])
                        pending_review_count += 1
                    else:
                        # A column reclassified back to NOT_PII must have
                        # any stale tag from an earlier run cleared too --
                        # see catalog_writeback.unset_pii_tag()'s docstring
                        # for the real bug this fixes.
                        cw.unset_pii_tag(conn, table, c["column_name"])
                    col_description = None
                    if g and g.success:
                        col_description = next(
                            (cc["description"] for cc in g.data.get("columns", []) if cc["column_name"] == c["column_name"]), None
                        )
                    # COLUMN_METADATA always records what the AI proposed,
                    # whether or not it was confident enough to auto-apply --
                    # the web UI's "PII Category" column is the proposal,
                    # "Live Tag" is what's actually enforced in Snowflake.
                    cw.upsert_column_metadata(
                        conn, table, c["column_name"], col_description,
                        category, confidence, c["reasoning"], model,
                    )

        for result in sql_results:
            cw.upsert_sql_example(conn, result)
        for rec in owner_recs:
            cw.upsert_owner_recommendation(conn, rec)
    finally:
        conn.close()
    print(
        f"  Wrote back {len(tables)} table(s), {pii_columns_found} PII column(s) auto-tagged, "
        f"{pending_review_count} sent to review queue (confidence < {REVIEW_CONFIDENCE_THRESHOLD})"
    )
    return pii_columns_found, pending_review_count


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--stage", choices=STAGES, help="Run a single stage (resumes from artifacts/catalog_snapshot.json where needed)")
    parser.add_argument("--databases", help="Comma-separated override for target databases")
    parser.add_argument("--dry-run", action="store_true", help="Generate and validate everything, skip writeback")
    args = parser.parse_args()

    databases = args.databases.split(",") if args.databases else target_databases()
    stages = [args.stage] if args.stage else STAGES

    summary = {}
    tables = None

    if "verify" in stages:
        _run_verify()
    if "seed" in stages:
        _run_seed()
    if "introspect" in stages:
        tables = _run_introspect(databases)
    elif os.path.exists(_snapshot_path()):
        tables = load_snapshot(_snapshot_path())

    if tables is None and any(s in stages for s in ["glossary", "pii", "sql_examples", "writeback"]):
        print("No catalog snapshot found -- run with --stage introspect first.", file=sys.stderr)
        sys.exit(1)

    if "glossary" in stages:
        glossary_results = _run_glossary(tables)
    else:
        glossary_results = _load_generation_cache("glossary_results")

    if "pii" in stages:
        pii_results = _run_pii(tables)
    else:
        pii_results = _load_generation_cache("pii_results")

    if "sql_examples" in stages:
        sql_results = _run_sql_examples(tables)
    else:
        sql_results = _load_dataclass_list(SqlExampleResult, "sql_examples_results")

    if "owner" in stages:
        owner_recs = _run_owner()
    else:
        owner_recs = _load_dataclass_list(OwnerRecommendation, "owner_results")

    if "writeback" in stages and not args.dry_run:
        pii_found, pending_review = _run_writeback(tables, glossary_results, pii_results, sql_results, owner_recs)
        summary["pii_columns_found"] = pii_found
        summary["pending_review"] = pending_review
    elif args.dry_run:
        print("=== Stage: writeback SKIPPED (--dry-run) ===")

    if "masking" in stages:
        _run_masking()

    if "readiness" in stages:
        readiness_scores = compute_and_store_readiness_scores(tables, glossary_results, pii_results, sql_results, owner_recs)
        summary["readiness_scores"] = readiness_scores

    if "embeddings" in stages:
        _run_embeddings(tables, glossary_results)

    summary["tables_processed"] = len(tables) if tables else 0
    summary["sql_examples_validated"] = sum(1 for r in sql_results if r.validated)
    summary["sql_examples_total"] = len(sql_results)
    summary["owner_recommendations"] = len(owner_recs)

    print("\n=== Run summary ===")
    print(json.dumps(summary, indent=2))
    with open(f"{artifacts_dir()}/run_summary.json", "w") as f:
        json.dump(summary, f, indent=2)


if __name__ == "__main__":
    main()
