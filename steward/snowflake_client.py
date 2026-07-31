"""
Key-pair auth connection factory. Every connection this project opens sets
QUERY_TAG='ai_data_steward' -- owner.py's ACCESS_HISTORY attribution filters
this tag out so the tool's own introspection/validation queries don't
inflate the one trial user's own access count before attribution runs.
See steward/owner.py for why that matters.
"""
import snowflake.connector
from cryptography.hazmat.primitives import serialization

from steward.config import QUERY_TAG, snowflake_config


def _load_private_key_der(path: str) -> bytes:
    with open(path, "rb") as f:
        private_key = serialization.load_pem_private_key(f.read(), password=None)
    return private_key.private_bytes(
        encoding=serialization.Encoding.DER,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )


def connect():
    cfg = snowflake_config()
    conn = snowflake.connector.connect(
        account=cfg.account,
        user=cfg.user,
        role=cfg.role,
        warehouse=cfg.warehouse,
        private_key=_load_private_key_der(cfg.private_key_path),
    )
    cur = conn.cursor()
    cur.execute(f"ALTER SESSION SET QUERY_TAG = '{QUERY_TAG}'")
    cur.close()
    return conn
