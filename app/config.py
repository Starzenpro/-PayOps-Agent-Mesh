"""Settings for the synthetic, offline PayOps demo."""
from dataclasses import dataclass
from decimal import Decimal
from functools import lru_cache
from os import getenv


@dataclass(frozen=True)
class Settings:
    audit_log_path: str
    anomaly_z_threshold: float = 2.0
    reconciliation_amount_tolerance: Decimal = Decimal("0.01")
    anthropic_configured: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings(audit_log_path=getenv("AUDIT_LOG_PATH", ".payops/audit.jsonl"))
