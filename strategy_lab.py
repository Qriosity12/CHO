"""
strategy_lab.py — Clean v2 backend for the "TiterStrip" cell-culture strategy workbench.

This module is intentionally self-contained and small. It powers the redesigned
visual-analytics workflow (Setup -> Compare -> What-if -> Decide) and is the ONLY
backend the new front-end talks to. It does NOT touch the legacy 30k-line
/api/compare-groups handler in app.py.

What it does:
  1. Ports the rule-based 14-day fed-batch prediction dynamics (logistic growth +
     nutrient consumption + lactate/ammonia accumulation + titer accumulation),
     faithful to app.py's `_fallback_next_state` / `_comparison_modifiers`.
  2. Adds a PER-DAY confidence band via a small perturbation ensemble, so the
     front-end can draw a credible-interval corridor on the predicted titer that
     fans out over the horizon.
  3. Returns a single lean, well-typed contract that maps 1:1 onto the TiterStrip
     glyph (titer spine + band + feed marks + metabolic-stress lane + verdict cap),
     plus the "divergence day" (first day strategies become distinguishable).

Mounted by app.py via:  `from strategy_lab import router as strategy_lab_router;
                          app.include_router(strategy_lab_router)`
"""
from __future__ import annotations

import math
from typing import Any, Dict, List, Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

router = APIRouter(prefix="/api/v2", tags=["strategy-lab"])


# ============================================================================
# Domain tables (ported from app.py so this module stands alone)
# ============================================================================

CELL_PROFILES: Dict[str, Dict[str, Any]] = {
    "NK":     {"label": "NK",     "default_medium": "NK专用无血清培养基", "default_factors": ["IL-2", "IL-15"],                       "growth_factor": 1.10, "response_factor": 1.08, "carrying_capacity": 18.0, "initial_vcd": 0.8},
    "CIK":    {"label": "CIK",    "default_medium": "CIK专用培养基",      "default_factors": ["IL-2", "IFN-gamma", "anti-CD3"],        "growth_factor": 1.16, "response_factor": 1.04, "carrying_capacity": 22.0, "initial_vcd": 0.7},
    "Nkt":    {"label": "NKT",    "default_medium": "RPMI-1640",          "default_factors": ["IL-2", "IL-15", "IL-21"],               "growth_factor": 1.08, "response_factor": 1.12, "carrying_capacity": 16.0, "initial_vcd": 0.6},
    "DC":     {"label": "DC",     "default_medium": "DC专用培养基",       "default_factors": ["GM-CSF", "IL-4", "TNF-alpha"],          "growth_factor": 0.92, "response_factor": 1.10, "carrying_capacity": 8.0,  "initial_vcd": 0.5},
    "DC-CIK": {"label": "DC-CIK", "default_medium": "DC-CIK共培养基",     "default_factors": ["GM-CSF", "IL-4", "IL-2", "anti-CD3"],    "growth_factor": 1.12, "response_factor": 1.15, "carrying_capacity": 20.0, "initial_vcd": 0.6},
}

COMMON_MEDIA: Dict[str, float] = {
    "RPMI-1640": 1.00, "IMDM": 0.98, "DMEM": 0.94, "X-VIVO 15": 1.03, "AIM-V": 1.02,
}
DEDICATED_MEDIA = {p["default_medium"]: 1.06 for p in CELL_PROFILES.values()}

FACTOR_OPTIONS = ["IL-2", "IL-4", "IL-7", "IL-15", "IL-21", "IFN-gamma", "GM-CSF", "TNF-alpha", "anti-CD3", "human AB serum"]

STRATEGY_TEMPLATES: Dict[str, Dict[str, Any]] = {
    "standard": {"label": "标准两周补料", "events": [
        {"day": 3, "Feed_Glc": 0.35, "Feed_Gln": 0.15, "Feed_BRvol": 0.10, "media_exchange_pct": 0},
        {"day": 5, "Feed_Glc": 0.45, "Feed_Gln": 0.18, "Feed_BRvol": 0.12, "media_exchange_pct": 0},
        {"day": 7, "Feed_Glc": 0.50, "Feed_Gln": 0.20, "Feed_BRvol": 0.15, "media_exchange_pct": 20},
        {"day": 10, "Feed_Glc": 0.45, "Feed_Gln": 0.16, "Feed_BRvol": 0.12, "media_exchange_pct": 0},
        {"day": 12, "Feed_Glc": 0.35, "Feed_Gln": 0.12, "Feed_BRvol": 0.08, "media_exchange_pct": 0},
    ]},
    "conservative": {"label": "低强度补料", "events": [
        {"day": 4, "Feed_Glc": 0.25, "Feed_Gln": 0.10, "Feed_BRvol": 0.06, "media_exchange_pct": 0},
        {"day": 7, "Feed_Glc": 0.30, "Feed_Gln": 0.12, "Feed_BRvol": 0.08, "media_exchange_pct": 15},
        {"day": 10, "Feed_Glc": 0.30, "Feed_Gln": 0.10, "Feed_BRvol": 0.06, "media_exchange_pct": 0},
        {"day": 13, "Feed_Glc": 0.20, "Feed_Gln": 0.08, "Feed_BRvol": 0.04, "media_exchange_pct": 0},
    ]},
    "intensive": {"label": "高密度补料", "events": [
        {"day": 2, "Feed_Glc": 0.40, "Feed_Gln": 0.16, "Feed_BRvol": 0.12, "media_exchange_pct": 0},
        {"day": 4, "Feed_Glc": 0.55, "Feed_Gln": 0.22, "Feed_BRvol": 0.16, "media_exchange_pct": 0},
        {"day": 6, "Feed_Glc": 0.65, "Feed_Gln": 0.24, "Feed_BRvol": 0.18, "media_exchange_pct": 20},
        {"day": 8, "Feed_Glc": 0.60, "Feed_Gln": 0.22, "Feed_BRvol": 0.16, "media_exchange_pct": 0},
        {"day": 10, "Feed_Glc": 0.50, "Feed_Gln": 0.18, "Feed_BRvol": 0.12, "media_exchange_pct": 20},
        {"day": 12, "Feed_Glc": 0.40, "Feed_Gln": 0.14, "Feed_BRvol": 0.10, "media_exchange_pct": 0},
    ]},
    "exchange_first": {"label": "换液优先", "events": [
        {"day": 3, "Feed_Glc": 0.20, "Feed_Gln": 0.08, "Feed_BRvol": 0.05, "media_exchange_pct": 20},
        {"day": 6, "Feed_Glc": 0.25, "Feed_Gln": 0.10, "Feed_BRvol": 0.06, "media_exchange_pct": 30},
        {"day": 9, "Feed_Glc": 0.25, "Feed_Gln": 0.10, "Feed_BRvol": 0.06, "media_exchange_pct": 25},
        {"day": 12, "Feed_Glc": 0.20, "Feed_Gln": 0.08, "Feed_BRvol": 0.05, "media_exchange_pct": 20},
    ]},
}

# Identity colors handed to strategies in order (used everywhere in the UI).
PALETTE = ["#2563eb", "#db2777", "#059669", "#d97706", "#7c3aed", "#0891b2", "#dc2626", "#65a30d"]

OBJECTIVE_WEIGHTS = {"expansion": 0.25, "titer": 0.35, "safety": 0.20, "medium_fit": 0.10, "feed_cost": 0.10}


def _clip(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, float(v)))


def _norm_weights(w: Optional[Dict[str, float]]) -> Dict[str, float]:
    """Normalize objective weights to sum 1; fall back to defaults for missing/invalid input."""
    base = dict(OBJECTIVE_WEIGHTS)
    if w:
        for k in base:
            try:
                base[k] = max(0.0, float(w.get(k, base[k])))
            except (TypeError, ValueError):
                pass
    total = sum(base.values())
    return {k: v / total for k, v in base.items()} if total > 0 else dict(OBJECTIVE_WEIGHTS)


# ============================================================================
# Request / response models (the lean v2 contract)
# ============================================================================

class FeedEvent(BaseModel):
    day: int
    Feed_Glc: float = 0.0
    Feed_Gln: float = 0.0
    Feed_BRvol: float = 0.0
    media_exchange_pct: float = 0.0
    sampling: bool = False


class StrategyIn(BaseModel):
    id: str
    name: str
    color: Optional[str] = None
    cell_type: str = "NK"
    medium_type: str = "RPMI-1640"
    factors: List[str] = Field(default_factory=list)
    # Optional initial-state overrides; keys among VCD/Glc/Gln/Lac/Amm
    initial_state: Optional[Dict[str, float]] = None
    feed_events: List[FeedEvent] = Field(default_factory=list)
    parent_id: Optional[str] = None  # set when this row is a what-if fork


class CompareRequest(BaseModel):
    horizon_days: int = 14
    strategies: List[StrategyIn]
    titer_goal: Optional[float] = None       # constraint: desired final titer
    max_feed_load: Optional[float] = None     # constraint: 0..1
    use_trained_model: bool = False           # reuse the trained dynamics model if one exists
    objective_weights: Optional[Dict[str, float]] = None  # expansion/titer/safety/medium_fit/feed_cost


# ============================================================================
# Prediction dynamics (faithful port of app.py rule-based engine)
# ============================================================================

def _media_score(cell_type: str, medium_type: str) -> float:
    profile = CELL_PROFILES.get(cell_type, CELL_PROFILES["NK"])
    score = {**{k: v for k, v in COMMON_MEDIA.items()}, **DEDICATED_MEDIA}.get(medium_type, 0.96)
    if medium_type == profile["default_medium"]:
        score = max(score, 1.08)
    elif medium_type in COMMON_MEDIA:
        if cell_type in {"NK", "CIK", "Nkt", "DC-CIK"} and medium_type == "RPMI-1640":
            score *= 1.02
        if cell_type == "DC" and medium_type in {"DMEM", "RPMI-1640"}:
            score *= 0.96
    else:
        score *= 0.94
    return round(_clip(score, 0.82, 1.12), 4)


def _factor_score(cell_type: str, factors: List[str]) -> float:
    profile = CELL_PROFILES.get(cell_type, CELL_PROFILES["NK"])
    expected = set(profile["default_factors"])
    provided = set(factors or [])
    score = 1.0 + len(expected & provided) * 0.035 + len(provided - expected) * 0.006 - len(expected - provided) * 0.025
    return round(_clip(score, 0.86, 1.18), 4)


def _modifiers(s: StrategyIn) -> Dict[str, float]:
    profile = CELL_PROFILES.get(s.cell_type, CELL_PROFILES["NK"])
    media = _media_score(s.cell_type, s.medium_type)
    factors = _factor_score(s.cell_type, s.factors)
    growth = profile["growth_factor"] * media * factors
    response = profile["response_factor"] * (0.6 * factors + 0.4 * media)
    return {
        "media_score": media,
        "factor_score": factors,
        "growth_modifier": round(_clip(growth, 0.70, 1.55), 4),
        "response_modifier": round(_clip(response, 0.70, 1.60), 4),
        "carrying_capacity": float(profile["carrying_capacity"]),
    }


def _initial_state(s: StrategyIn) -> Dict[str, float]:
    profile = CELL_PROFILES.get(s.cell_type, CELL_PROFILES["NK"])
    state = {
        "VCD": float(profile["initial_vcd"]), "Glc": 8.0, "Gln": 3.0, "Amm": 0.20,
        "Lac": 0.60, "Titer": 45.0 * float(profile["response_factor"]), "DCD": 0.04, "Lysed": 0.01,
    }
    for key, val in (s.initial_state or {}).items():
        try:
            fv = float(val)
            if math.isfinite(fv):
                state[key] = fv
        except (TypeError, ValueError):
            continue
    return state


def _events_by_day(events: List[FeedEvent], horizon: int) -> Dict[int, Dict[str, float]]:
    """Aggregate feed events onto integer days (summing boluses, max exchange)."""
    out: Dict[int, Dict[str, float]] = {}
    for ev in events:
        d = int(ev.day)
        if d < 0 or d > horizon:
            continue
        slot = out.setdefault(d, {"Feed_Glc": 0.0, "Feed_Gln": 0.0, "Feed_BRvol": 0.0, "media_exchange_pct": 0.0, "sampling": False})
        slot["Feed_Glc"] += float(ev.Feed_Glc)
        slot["Feed_Gln"] += float(ev.Feed_Gln)
        slot["Feed_BRvol"] += float(ev.Feed_BRvol)
        slot["media_exchange_pct"] = max(slot["media_exchange_pct"], float(ev.media_exchange_pct))
        slot["sampling"] = slot["sampling"] or bool(ev.sampling)
    return out


def _step(state: Dict[str, float], controls: Dict[str, float], mod: Dict[str, float]) -> Dict[str, float]:
    """One-day fed-batch update — logistic VCD growth + nutrients + waste + titer."""
    vcd, glc, gln = state["VCD"], state["Glc"], state["Gln"]
    amm, lac, titer = state["Amm"], state["Lac"], state["Titer"]
    dcd, lysed = state["DCD"], state["Lysed"]

    exch = _clip(controls.get("media_exchange_pct", 0.0), 0.0, 80.0) / 100.0
    glc = glc * (1 - exch) + 8.0 * exch + controls.get("Feed_Glc", 0.0) * 4.2
    gln = gln * (1 - exch) + 3.0 * exch + controls.get("Feed_Gln", 0.0) * 3.0
    amm *= (1 - exch * 0.75)
    lac *= (1 - exch * 0.75)

    nutrient_limit = _clip(min(glc / 5.5, gln / 2.0), 0.12, 1.20)
    waste_penalty = 1.0 / (1.0 + max(0.0, lac - 12.0) * 0.06 + max(0.0, amm - 3.0) * 0.16)
    feed_stress = max(0.0, controls.get("Feed_Glc", 0.0) + controls.get("Feed_Gln", 0.0) - 1.1) * 0.05
    growth_rate = 0.27 * mod["growth_modifier"] * nutrient_limit * waste_penalty - feed_stress
    carrying = max(1.0, mod["carrying_capacity"])
    next_vcd = max(0.0, vcd + vcd * growth_rate * (1.0 - vcd / carrying))

    cons = max(0.1, next_vcd)
    glc = max(0.0, glc - cons * (0.22 + 0.06 * mod["growth_modifier"]))
    gln = max(0.0, gln - cons * (0.09 + 0.03 * mod["growth_modifier"]))
    lac = max(0.0, lac + next_vcd * 0.11 * max(growth_rate, 0.02))
    amm = max(0.0, amm + next_vcd * 0.035 + max(0.0, controls.get("Feed_Gln", 0.0) - 0.2) * 0.08)

    stress = max(0.0, 0.22 - nutrient_limit) + max(0.0, lac - 18.0) * 0.01 + max(0.0, amm - 4.0) * 0.025
    next_dcd = max(0.0, dcd + stress * 0.16 + max(0.0, vcd - next_vcd) * 0.25)
    next_lysed = _clip(lysed + stress * 0.015 + next_dcd * 0.001, 0.0, 1.0)
    next_titer = max(0.0, titer + max(0.0, next_vcd) * mod["response_modifier"] * waste_penalty * 3.2)

    return {"VCD": next_vcd, "Glc": glc, "Gln": gln, "Amm": amm, "Lac": lac,
            "Titer": next_titer, "DCD": next_dcd, "Lysed": next_lysed}


def _simulate(state0: Dict[str, float], events: Dict[int, Dict[str, float]], mod: Dict[str, float], horizon: int, step_fn=_step) -> List[Dict[str, float]]:
    """Return the daily state list (length horizon+1). step_fn lets us swap in a trained model."""
    state = dict(state0)
    traj = [dict(state)]
    for day in range(horizon):
        state = step_fn(state, events.get(day, {}), mod)
        traj.append(dict(state))
    return traj


def _load_trained_resources():
    """Lazily reuse the trained next-state model cached by app.py, or None if unavailable.
    Imported lazily so this module stays importable on its own (app.py imports it)."""
    try:
        from app import _load_cached_predict_resources  # noqa: WPS433
        return _load_cached_predict_resources()
    except Exception:
        return None


def _make_trained_step(resources, s: StrategyIn):
    """Build a step_fn that runs the trained dynamics model for this strategy."""
    from app import _predict_next_with_trained_model, ComparisonArm  # noqa: WPS433
    model, scaler, state_cols, input_cols = resources
    arm = ComparisonArm(id=s.id, name=s.name, cell_type=s.cell_type, medium_type=s.medium_type,
                        custom_factors=list(s.factors or []))

    def step(state, controls, mod):
        ctrl = {
            "Feed_Glc": controls.get("Feed_Glc", 0.0), "Feed_Gln": controls.get("Feed_Gln", 0.0),
            "Feed_BRvol": controls.get("Feed_BRvol", 0.0),
            "medium_exchange_pct": controls.get("media_exchange_pct", 0.0),  # app uses 'medium_'
            "cytokine_boost": 0.0, "temp": 37.0, "pH": 7.2, "DO": 50.0, "Stir": 100.0,
        }
        return _predict_next_with_trained_model(model, scaler, state_cols, input_cols, state, ctrl, arm, mod)
    return step


# normalized metabolic-stress index per day (Lac + Amm), 0..1, for the heat-lane
def _stress_index(lac: float, amm: float) -> float:
    return round(_clip(max(0.0, lac - 1.5) / 22.0 + max(0.0, amm - 0.5) / 7.0, 0.0, 1.0), 3)


# ============================================================================
# Confidence band: a small perturbation ensemble run over the full horizon
# ============================================================================

# Each scenario transforms (initial_state, events, modifiers) to capture the
# realistic uncertainty sources: seed density, starting nutrients/waste, feed
# delivery accuracy, and biological growth-rate variability.
ENSEMBLE = [
    {"vcd": 0.82, "nutr": 1.0,  "waste": 1.0, "feed": 1.0,  "growth": 1.0,  "resp": 1.0},   # low seed
    {"vcd": 1.18, "nutr": 1.0,  "waste": 1.0, "feed": 1.0,  "growth": 1.0,  "resp": 1.0},   # high seed
    {"vcd": 1.0,  "nutr": 0.85, "waste": 1.0, "feed": 1.0,  "growth": 1.0,  "resp": 1.0},   # nutrient-poor start
    {"vcd": 1.0,  "nutr": 1.0,  "waste": 1.6, "feed": 1.0,  "growth": 1.0,  "resp": 1.0},   # metabolic stress start
    {"vcd": 1.0,  "nutr": 1.0,  "waste": 1.0, "feed": 0.85, "growth": 1.0,  "resp": 1.0},   # under-feeding
    {"vcd": 1.0,  "nutr": 1.0,  "waste": 1.0, "feed": 1.15, "growth": 1.0,  "resp": 1.0},   # over-feeding
    {"vcd": 1.0,  "nutr": 1.0,  "waste": 1.0, "feed": 1.0,  "growth": 0.93, "resp": 0.96},  # slow line
    {"vcd": 1.0,  "nutr": 1.0,  "waste": 1.0, "feed": 1.0,  "growth": 1.07, "resp": 1.05},  # fast line
]


def _ensemble_titer(state0: Dict[str, float], events: Dict[int, Dict[str, float]], mod: Dict[str, float], horizon: int, step_fn=_step) -> List[List[float]]:
    """Return per-day list of titer values across all ensemble scenarios."""
    per_day: List[List[float]] = [[] for _ in range(horizon + 1)]
    for sc in ENSEMBLE:
        s0 = dict(state0)
        s0["VCD"] *= sc["vcd"]
        s0["Glc"] *= sc["nutr"]; s0["Gln"] *= sc["nutr"]
        s0["Lac"] *= sc["waste"]; s0["Amm"] *= sc["waste"]
        ev = {d: {**c, "Feed_Glc": c.get("Feed_Glc", 0) * sc["feed"], "Feed_Gln": c.get("Feed_Gln", 0) * sc["feed"]}
              for d, c in events.items()}
        m = {**mod, "growth_modifier": mod["growth_modifier"] * sc["growth"], "response_modifier": mod["response_modifier"] * sc["resp"]}
        traj = _simulate(s0, ev, m, horizon, step_fn)
        for d, st in enumerate(traj):
            per_day[d].append(st["Titer"])
    return per_day


# ============================================================================
# Metrics + verdict
# ============================================================================

def _dominates(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    ge = (a["expansion_fold"] >= b["expansion_fold"] and a["final_titer"] >= b["final_titer"]
          and a["risk_score"] <= b["risk_score"] and a["feed_load"] <= b["feed_load"])
    gt = (a["expansion_fold"] > b["expansion_fold"] or a["final_titer"] > b["final_titer"]
          or a["risk_score"] < b["risk_score"] or a["feed_load"] < b["feed_load"])
    return ge and gt


def _build_strategy_result(s: StrategyIn, horizon: int, req: CompareRequest, trained=None) -> Dict[str, Any]:
    mod = _modifiers(s)
    state0 = _initial_state(s)
    events = _events_by_day(s.feed_events, horizon)
    step_fn = _make_trained_step(trained, s) if trained else _step
    traj = _simulate(state0, events, mod, horizon, step_fn)
    band = _ensemble_titer(state0, events, mod, horizon, step_fn)

    # daily trajectory points with per-day confidence band + dual-tone gain + stress + feed marks
    points: List[Dict[str, Any]] = []
    prev_titer = 0.0
    for d, st in enumerate(traj):
        ens = band[d]
        ev = events.get(d, {})
        points.append({
            "day": d,
            "titer": round(st["Titer"], 2),
            "titer_lo": round(min(ens), 2),
            "titer_hi": round(max(ens), 2),
            "titer_gain": round(max(0.0, st["Titer"] - prev_titer), 2),
            "VCD": round(st["VCD"], 3), "Glc": round(st["Glc"], 3), "Gln": round(st["Gln"], 3),
            "Amm": round(st["Amm"], 3), "Lac": round(st["Lac"], 3), "DCD": round(st["DCD"], 3),
            "stress": _stress_index(st["Lac"], st["Amm"]),
            "feed": {
                "Feed_Glc": round(float(ev.get("Feed_Glc", 0.0)), 3),
                "Feed_Gln": round(float(ev.get("Feed_Gln", 0.0)), 3),
                "media_exchange_pct": round(float(ev.get("media_exchange_pct", 0.0)), 1),
                "sampling": bool(ev.get("sampling", False)),
            },
        })
        prev_titer = st["Titer"]

    initial, final = traj[0], traj[-1]
    v0 = max(initial["VCD"], 1e-6)
    expansion = final["VCD"] / v0
    final_titer = final["Titer"]
    max_lac = max(st["Lac"] for st in traj)
    max_amm = max(st["Amm"] for st in traj)
    max_dcd = max(st["DCD"] for st in traj)
    total_glc = sum(c.get("Feed_Glc", 0.0) for c in events.values())
    total_gln = sum(c.get("Feed_Gln", 0.0) for c in events.values())
    total_brvol = sum(c.get("Feed_BRvol", 0.0) for c in events.values())

    waste_risk = _clip(max(0.0, max_lac - 15.0) / 25.0 + max(0.0, max_amm - 4.0) / 10.0 + max(0.0, max_dcd - 3.0) / 15.0, 0.0, 1.0)
    feed_load = _clip((total_glc + total_gln + total_brvol) / 6.0, 0.0, 1.0)
    comps = {
        "expansion": _clip(expansion / 8.0, 0.0, 1.25),
        "titer": _clip(final_titer / 360.0, 0.0, 1.25),
        "safety": 1.0 - waste_risk,
        "medium_fit": _clip((mod["media_score"] + mod["factor_score"]) / 2.2, 0.0, 1.0),
        "feed_cost": 1.0 - feed_load,
    }
    weights = _norm_weights(req.objective_weights)
    score = round(100.0 * sum(weights[k] * comps[k] for k in comps), 2)

    flags: List[str] = []
    if max_lac > 18: flags.append("乳酸偏高")
    if max_amm > 4: flags.append("氨累积风险")
    if final["Glc"] < 1.0: flags.append("葡萄糖接近耗竭")
    if final["Gln"] < 0.4: flags.append("谷氨酰胺接近耗竭")

    # constraints
    violations: List[str] = []
    if req.titer_goal is not None and final_titer < req.titer_goal:
        violations.append(f"终点Titer {final_titer:.0f} < 目标 {req.titer_goal:.0f}")
    if req.max_feed_load is not None and feed_load > req.max_feed_load:
        violations.append(f"补料负荷 {feed_load:.2f} > 上限 {req.max_feed_load:.2f}")
    constraint_pass = len(violations) == 0

    # per-day confidence: relative final band width -> score & grade
    final_width = max(band[-1]) - min(band[-1])
    width_ratio = final_width / max(final_titer, 1e-6)
    confidence = round(_clip(1.0 - width_ratio * 1.8, 0.40, 0.97), 3)
    grade = "高" if confidence >= 0.78 else ("中" if confidence >= 0.6 else "低")
    robust_grade = "A" if width_ratio < 0.16 else ("B" if width_ratio < 0.30 else "C")

    # verdict donut: per-arc "goodness" 0..1 (cost / risk / spec)
    verdict = {
        "final_titer": round(final_titer, 1),
        "cost_good": round(1.0 - feed_load, 3),
        "risk_good": round(1.0 - waste_risk, 3),
        "spec_good": 1.0 if constraint_pass else 0.4,
    }

    # drivers (why-it-won, 1-2 short strings)
    drivers: List[str] = []
    comp_rank = sorted(comps.items(), key=lambda kv: kv[1], reverse=True)
    label_map = {"expansion": "扩增强", "titer": "产量高", "safety": "代谢安全", "medium_fit": "培养基匹配", "feed_cost": "补料经济"}
    drivers.append(label_map[comp_rank[0][0]])
    if mod["factor_score"] >= 1.06:
        drivers.append("因子配比到位")
    elif mod["media_score"] >= 1.06:
        drivers.append("专用基增益")
    else:
        drivers.append(label_map[comp_rank[1][0]])

    return {
        "id": s.id, "name": s.name, "color": s.color, "parent_id": s.parent_id,
        "cell_type": s.cell_type, "medium_type": s.medium_type, "factors": list(s.factors or []),
        "trajectory": points,
        "metrics": {
            "final_titer": round(final_titer, 1), "peak_titer": round(max(st["Titer"] for st in traj), 1),
            "expansion_fold": round(expansion, 2), "final_vcd": round(final["VCD"], 2),
            "score": score, "risk_score": round(waste_risk, 3), "feed_load": round(feed_load, 3),
            "confidence": confidence, "confidence_grade": grade, "robust_grade": robust_grade,
            "max_lac": round(max_lac, 2), "max_amm": round(max_amm, 2),
            "score_components": {k: round(v, 3) for k, v in comps.items()},
            "constraint_pass": constraint_pass, "violations": violations,
            "verdict": verdict, "drivers": drivers, "flags": flags,
            "pareto": False,  # filled in after all strategies computed
        },
    }


# ============================================================================
# Endpoints
# ============================================================================

@router.get("/options")
async def options() -> Dict[str, Any]:
    """Everything the Setup form needs to populate, plus a ready demo cohort."""
    cells = [{"value": k, "label": v["label"], "default_medium": v["default_medium"],
              "default_factors": v["default_factors"]} for k, v in CELL_PROFILES.items()]
    media = ([{"value": k, "label": k, "class": "通用培养基"} for k in COMMON_MEDIA]
             + [{"value": k, "label": k, "class": "专用培养基"} for k in DEDICATED_MEDIA])
    templates = [{"value": k, "label": v["label"], "events": v["events"]} for k, v in STRATEGY_TEMPLATES.items()]
    demo = _demo_cohort()
    return {"cell_types": cells, "media": media, "factors": FACTOR_OPTIONS,
            "templates": templates, "palette": PALETTE, "demo_cohort": demo}


def _demo_cohort() -> List[Dict[str, Any]]:
    specs = [
        ("NK", CELL_PROFILES["NK"]["default_medium"], CELL_PROFILES["NK"]["default_factors"], "standard", "NK · 专用基 · 标准"),
        ("CIK", "RPMI-1640", CELL_PROFILES["CIK"]["default_factors"], "intensive", "CIK · RPMI · 高密度"),
        ("DC-CIK", "IMDM", CELL_PROFILES["DC-CIK"]["default_factors"], "exchange_first", "DC-CIK · IMDM · 换液"),
    ]
    out = []
    for i, (cell, med, fac, tpl, name) in enumerate(specs):
        out.append({
            "id": f"arm-{i+1}", "name": name, "color": PALETTE[i % len(PALETTE)],
            "cell_type": cell, "medium_type": med, "factors": fac,
            "template": tpl, "feed_events": STRATEGY_TEMPLATES[tpl]["events"], "parent_id": None,
        })
    return out


@router.post("/compare")
async def compare(req: CompareRequest) -> Dict[str, Any]:
    horizon = int(_clip(req.horizon_days, 7, 28))
    trained = _load_trained_resources() if req.use_trained_model else None
    results = [_build_strategy_result(s, horizon, req, trained) for s in req.strategies]

    # Pareto front over (expansion up, titer up, risk down, feed_load down)
    summ = [{"id": r["id"], **{k: r["metrics"][k] for k in ("expansion_fold", "final_titer", "risk_score", "feed_load")}} for r in results]
    for r in results:
        me = next(x for x in summ if x["id"] == r["id"])
        r["metrics"]["pareto"] = not any(_dominates(o, me) for o in summ if o["id"] != r["id"])

    ranking = [r["id"] for r in sorted(results, key=lambda r: r["metrics"]["score"], reverse=True)]
    best_id = ranking[0] if ranking else None

    # Divergence day: the first day from which the TOP-2 strategies (by score)
    # have non-overlapping confidence bands AND stay separated through the horizon.
    # Computed on the top-2 (the strategies you'd actually choose between) and by
    # scanning backwards, so it ignores the trivial baseline offset at D0 and
    # correctly handles early crossings (an early leader overtaken by the winner).
    # null => the top contenders remain statistically tied even at harvest.
    divergence_day = None
    if len(results) >= 2:
        by_id = {r["id"]: r for r in results}
        a, b = by_id[ranking[0]]["trajectory"], by_id[ranking[1]]["trajectory"]
        def _overlap(d: int) -> bool:
            return a[d]["titer_lo"] <= b[d]["titer_hi"] and b[d]["titer_lo"] <= a[d]["titer_hi"]
        if not _overlap(horizon):  # they are separated at harvest, find where it began
            divergence_day = 1
            for d in range(horizon, 0, -1):
                if _overlap(d):
                    divergence_day = d + 1
                    break

    return {
        "days": list(range(horizon + 1)),
        "strategies": results,
        "divergence_day": divergence_day,
        "ranking": ranking,
        "best_id": best_id,
        "meta": {
            "prediction_mode": "trained_model_v2" if trained else "rule_based_v2",
            "trained_requested": bool(req.use_trained_model),
            "trained_used": bool(trained),
            "horizon_days": horizon,
            "note": ("已复用训练好的动态模型 + 扰动集成置信区间。" if trained
                     else ("请求了训练模型但当前没有可用模型，已回退到规则动力学预测。" if req.use_trained_model
                           else "规则动力学预测 + 扰动集成置信区间；如需更高精度可在训练后勾选使用训练模型。")),
        },
    }
