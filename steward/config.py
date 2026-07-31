"""
Single place env vars get resolved -- same pattern as
universal-data-quality-platform's dq_platform/config.py. Nothing here
holds a secret directly; SNOWFLAKE_PRIVATE_KEY_PATH points at a gitignored
file, never an env var containing key material itself.
"""
import os
from dataclasses import dataclass

QUERY_TAG = "ai_data_steward"

# PII classifications below this confidence go to the review queue
# instead of being written straight to Snowflake's COMMENT/TAG metadata.
REVIEW_CONFIDENCE_THRESHOLD = 0.85

PII_CATEGORIES = [
    "NAME", "EMAIL", "PHONE", "ADDRESS", "NATIONAL_ID", "FINANCIAL",
    "DEVICE_OR_NETWORK_ID", "DATE_OF_BIRTH", "OTHER_DIRECT_IDENTIFIER",
    "INDIRECT_IDENTIFIER", "NOT_PII",
]


@dataclass(frozen=True)
class SnowflakeConfig:
    account: str
    user: str
    role: str
    warehouse: str
    private_key_path: str


def snowflake_config() -> SnowflakeConfig:
    return SnowflakeConfig(
        account=os.environ["SNOWFLAKE_ACCOUNT"],
        user=os.environ["SNOWFLAKE_USER"],
        role=os.environ.get("SNOWFLAKE_ROLE", "ACCOUNTADMIN"),
        warehouse=os.environ.get("SNOWFLAKE_WAREHOUSE", "COMPUTE_WH"),
        private_key_path=os.environ.get("SNOWFLAKE_PRIVATE_KEY_PATH", ".secrets/rsa_key.pem"),
    )


def target_databases() -> list[str]:
    raw = os.environ.get(
        "STEWARD_TARGET_DATABASES",
        "GARDEN_PLANTS,LIBRARY_CARD_CATALOG,SOCIAL_MEDIA_FLOODGATES,PII_PLAYGROUND",
    )
    return [db.strip() for db in raw.split(",") if db.strip()]


def ollama_base_url() -> str:
    return os.environ.get("OLLAMA_BASE_URL", "http://localhost:11434")


def ollama_model() -> str:
    return os.environ.get("OLLAMA_MODEL", "gemma4:latest")


def artifacts_dir() -> str:
    return os.environ.get("STEWARD_ARTIFACTS_DIR", "artifacts")
