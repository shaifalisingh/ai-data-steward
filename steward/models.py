"""Dataclasses shared across steward/*.py. Kept plain (asdict()-friendly)
so artifacts/catalog_snapshot.json round-trips through json.dump/load
without a custom encoder, same pattern as dq_platform's schema_profile.json."""
from dataclasses import asdict, dataclass, field
from typing import Any, Optional


@dataclass
class ColumnMetadata:
    column_name: str
    data_type: str
    ordinal_position: int
    is_nullable: bool
    existing_comment: Optional[str] = None
    sample_values: list = field(default_factory=list)


@dataclass
class TableMetadata:
    database_name: str
    schema_name: str
    table_name: str
    table_type: str
    row_count: Optional[int]
    existing_comment: Optional[str]
    columns: list[ColumnMetadata] = field(default_factory=list)

    @property
    def qualified_name(self) -> str:
        return f'"{self.database_name}"."{self.schema_name}"."{self.table_name}"'

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class GenerationResult:
    success: bool
    data: Optional[dict] = None
    error: Optional[str] = None
    attempts: int = 0


@dataclass
class OwnerRecommendation:
    database_name: str
    schema_name: str
    table_name: str
    recommended_owner: Optional[str]
    access_count_90d: int
    distinct_queries_90d: int
    total_distinct_users_90d: int
    caveat: str


@dataclass
class SqlExampleResult:
    database_name: str
    schema_name: str
    table_name: str
    sql_text: Optional[str]
    explanation: Optional[str]
    validated: bool
    validation_error: Optional[str] = None
