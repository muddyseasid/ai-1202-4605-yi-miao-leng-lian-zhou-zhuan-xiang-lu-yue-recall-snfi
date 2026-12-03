from dataclasses import dataclass, field
from typing import Any, Dict


@dataclass(frozen=True)
class ColdCrateTelemetryPoint:
    crate_id: str
    cld_obs_val: float
    cld_obs_unit: str
    cld_schema_ver: str
    cld_sampled_at: str
    cld_arrived_at: str
    cld_exp_arm: str = ""
    cld_arm_impr: int = 0
    cld_arm_fail: int = 0

    def serialize_cld_point(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "raw_value": self.cld_obs_val,
            "unit": self.cld_obs_unit,
            "schema_ver": self.cld_schema_ver,
            "sampled_at": self.cld_sampled_at,
            "ingested_at": self.cld_arrived_at,
            "arm": self.cld_exp_arm,
            "exposures": self.cld_arm_impr,
            "failures": self.cld_arm_fail,
        }


@dataclass(frozen=True)
class ColdCrateResolvedSignal:
    crate_id: str
    cld_canon_val: float
    cld_obs_unit: str
    cld_zscore: float
    cld_src_kind: str
    cld_schema_ver: str
    cld_fb_reason: str = ""
    cld_decay: float = 1.0

    def serialize_cld_signal(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "canonical_value": round(self.cld_canon_val, 6),
            "unit": self.cld_obs_unit,
            "z_score": round(self.cld_zscore, 6),
            "source_kind": self.cld_src_kind,
            "schema_ver": self.cld_schema_ver,
            "fallback_reason": self.cld_fb_reason,
            "decay_factor": round(self.cld_decay, 6),
        }


@dataclass(frozen=True)
class ColdCrateGuardrailSummary:
    cld_ctrl_n: int = 0
    cld_trt_n: int = 0
    cld_trt_fail: int = 0
    cld_chi2: float = 0.0
    cld_fail_rate: float = 0.0
    cld_breached: bool = False
    cld_breach_msg: str = ""

    def serialize_cld_guardrail(self) -> Dict[str, Any]:
        return {
            "control_exposures": self.cld_ctrl_n,
            "treatment_exposures": self.cld_trt_n,
            "treatment_failures": self.cld_trt_fail,
            "srm_chi2": round(self.cld_chi2, 6),
            "failure_rate": round(self.cld_fail_rate, 6),
            "breached": self.cld_breached,
            "breach_reason": self.cld_breach_msg,
        }


@dataclass(frozen=True)
class ColdCrateSignalBundle:
    cld_tel_gen: int
    cld_active_schema: str
    cld_signals: Dict[str, ColdCrateResolvedSignal] = field(default_factory=dict)
    cld_guardrail: ColdCrateGuardrailSummary = field(default_factory=ColdCrateGuardrailSummary)

    def serialize_cld_bundle(self) -> Dict[str, Any]:
        return {
            "telemetry_generation": self.cld_tel_gen,
            "active_schema": self.cld_active_schema,
            "signals": {k: v.serialize_cld_signal() for k, v in sorted(self.cld_signals.items())},
            "guardrail": self.cld_guardrail.serialize_cld_guardrail(),
        }
