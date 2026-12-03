"""疫苗冷链周转箱履约召回后端服务包。"""

from coldhaul.db_store import ColdChainLedger, resolve_cld_db_path
from coldhaul.pipeline import CrateRecallPipeline
from coldhaul.seed_loader import load_cld_baseline_seed, load_cld_dirty_bundle

PACKAGE_NAME = "coldhaul"
SERVICE_TITLE = "疫苗冷链周转箱履约召回"
DEFAULT_PORT = 18244
DEFAULT_ENDPOINT = "/api/v1/coldboxes"
METRIC_FIELD = "holdover_hours"
METRIC_UNIT = "hr"
ALT_METRIC_UNIT = "min"
ZONE_FIELD = "temp_band"
ARCHETYPE_MODE = "fulfillment"
RESULT_COLLECTION_KEY = "fulfillable_boxes"


def describe_cld_package() -> dict[str, object]:
    """返回服务包元信息，便于自检与路由清单核对。"""
    return {
        "package": PACKAGE_NAME,
        "title": SERVICE_TITLE,
        "port": DEFAULT_PORT,
        "endpoint": DEFAULT_ENDPOINT,
        "metric": METRIC_FIELD,
        "unit": METRIC_UNIT,
        "zone_field": ZONE_FIELD,
        "mode": ARCHETYPE_MODE,
    }


__all__ = [
    "ARCHETYPE_MODE",
    "DEFAULT_ENDPOINT",
    "DEFAULT_PORT",
    "METRIC_FIELD",
    "METRIC_UNIT",
    "PACKAGE_NAME",
    "RESULT_COLLECTION_KEY",
    "SERVICE_TITLE",
    "ZONE_FIELD",
    "ColdChainLedger",
    "CrateRecallPipeline",
    "describe_cld_package",
    "load_cld_baseline_seed",
    "load_cld_dirty_bundle",
    "resolve_cld_db_path",
]
