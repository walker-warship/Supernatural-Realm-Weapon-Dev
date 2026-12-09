"""The Power Score model for Supernatural Realm weapons.

Two directions, one set of formulas:

* evaluate(): you have a weapon's numbers -> get its Power Score.
* design():   you have a tier and a role   -> solve for the damage numbers.

All constants live in weapon_balance/data/*.json so nothing is hidden in code.
All results are calculated from the model, not playtested.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

DATA_DIR = Path(__file__).resolve().parent / "data"

PRESET_KEYS = (
    "swing_gap",
    "recovery",
    "hit_window_start",
    "crit_lock",
    "m1_range",
    "m1_width",
    "finisher_ratio",
    "critical_hits",
)


class ModelError(ValueError):
    """Bad input: unknown tier, impossible target, missing field, and so on."""


def _read(path: Path):
    with open(path, "r", encoding="utf-8") as fh:
        return json.load(fh)


# --------------------------------------------------------------------------
# Data objects
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Tier:
    id: str
    name: str
    low: float
    high: float
    target: float
    how: str
    rule: str


@dataclass(frozen=True)
class Archetype:
    id: str
    name: str
    example: str
    summary: str
    wins_through: str
    gives_up: str
    typical_tiers: Tuple[str, ...]
    preset: Dict[str, float]


@dataclass(frozen=True)
class Effect:
    id: str
    name: str
    kind: str  # "flat" or "per_unit"
    value: float
    unit: str
    agreed: bool
    source: str
    description: str
    exclusive_with: Tuple[str, ...]

    def points(self, amount: float = 1.0) -> float:
        return self.value if self.kind == "flat" else self.value * amount


class Config:
    """Loads every data file once."""

    def __init__(self, data_dir=None):
        base = Path(data_dir) if data_dir else DATA_DIR
        self.data_dir = base
        self.k = _read(base / "constants.json")

        self.tiers: List[Tier] = sorted(
            (
                Tier(
                    id=t["id"],
                    name=t["name"],
                    low=float(t["low"]),
                    high=float(t["high"]),
                    target=float(t["target"]),
                    how=t.get("how", ""),
                    rule=t.get("rule", ""),
                )
                for t in _read(base / "tiers.json")["tiers"]
            ),
            key=lambda t: t.low,
        )

        self.archetypes: List[Archetype] = [
            Archetype(
                id=a["id"],
                name=a["name"],
                example=a.get("example", ""),
                summary=a.get("summary", ""),
                wins_through=a.get("wins_through", ""),
                gives_up=a.get("gives_up", ""),
                typical_tiers=tuple(a.get("typical_tiers", [])),
                preset={key: float(a["preset"][key]) for key in PRESET_KEYS},
            )
            for a in _read(base / "archetypes.json")["archetypes"]
        ]

        self.effect_list: List[Effect] = [
            Effect(
                id=e["id"],
                name=e["name"],
                kind=e["kind"],
                value=float(e["value"]),
                unit=e.get("unit", ""),
                agreed=bool(e.get("agreed", False)),
                source=e.get("source", ""),
                description=e.get("description", ""),
                exclusive_with=tuple(e.get("exclusive_with", [])),
            )
            for e in _read(base / "effects.json")["effects"]
        ]
        self.effects: Dict[str, Effect] = {e.id: e for e in self.effect_list}

    # -- lookups ---------------------------------------------------------

    @property
    def dps_per_point(self) -> float:
        """One point of Damage score is worth this much DPS (41.9 / 100 = 0.419)."""
        return self.k["sword_baseline_dps"] / 100.0

    def tier(self, key) -> Tier:
        wanted = str(key).strip().lower()
        for t in self.tiers:
            if wanted in (t.id, t.name.lower()):
                return t
        raise ModelError(
            "Unknown tier '%s'. Choose from: %s" % (key, ", ".join(t.id for t in self.tiers))
        )

    def archetype(self, key) -> Archetype:
        wanted = str(key).strip().lower()
        for a in self.archetypes:
            if wanted in (a.id, a.name.lower()):
                return a
        raise ModelError(
            "Unknown role '%s'. Choose from: %s" % (key, ", ".join(a.id for a in self.archetypes))
        )

    def effect(self, key) -> Effect:
        if key in self.effects:
            return self.effects[key]
        raise ModelError(
            "Unknown effect '%s'. Known effects: %s" % (key, ", ".join(self.effects))
        )


@dataclass
class Weapon:
    """A weapon's numbers, at 400 stat points, Tier 7."""

    name: str
    m1: float
    finisher: float
    critical: float  # total across all Critical hits
    swing_gap: float
    recovery: float
    hit_window_start: float
    crit_lock: float
    m1_range: float
    m1_width: float
    critical_hits: int = 1
    tier: Optional[str] = None
    tier_speedup: bool = True
    effects: Dict[str, float] = field(default_factory=dict)  # effect id -> amount
    draft_effects: List[Tuple[str, float]] = field(default_factory=list)  # (name, points)
    note: str = ""

    @classmethod
    def from_dict(cls, d: dict) -> "Weapon":
        try:
            return cls(
                name=str(d["name"]),
                m1=float(d["m1"]),
                finisher=float(d["finisher"]),
                critical=float(d["critical"]),
                swing_gap=float(d["swing_gap"]),
                recovery=float(d["recovery"]),
                hit_window_start=float(d["hit_window_start"]),
                crit_lock=float(d["crit_lock"]),
                m1_range=float(d["m1_range"]),
                m1_width=float(d["m1_width"]),
                critical_hits=int(d.get("critical_hits", 1)),
                tier=d.get("tier"),
                tier_speedup=bool(d.get("tier_speedup", True)),
                effects={k: float(v) for k, v in d.get("effects", {}).items()},
                draft_effects=[
                    (str(e["name"]), float(e["points"])) for e in d.get("draft_effects", [])
                ],
                note=str(d.get("note", "")),
            )
        except KeyError as missing:
            raise ModelError("Weapon file is missing the field %s" % missing)
        except (TypeError, ValueError) as err:
            raise ModelError("Weapon file has a bad value: %s" % err)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "tier": self.tier,
            "m1": self.m1,
            "finisher": self.finisher,
            "critical": self.critical,
            "critical_hits": self.critical_hits,
            "swing_gap": self.swing_gap,
            "recovery": self.recovery,
            "hit_window_start": self.hit_window_start,
            "crit_lock": self.crit_lock,
            "m1_range": self.m1_range,
            "m1_width": self.m1_width,
            "tier_speedup": self.tier_speedup,
            "effects": dict(self.effects),
            "draft_effects": [{"name": n, "points": p} for n, p in self.draft_effects],
            "note": self.note,
        }


@dataclass
class UtilityRow:
    name: str
    detail: str
    points: float
    agreed: bool


@dataclass
class Evaluation:
    string_damage: float
    string_time: float
    m1_dps: float
    crit_dps: float  # DPS counting a Critical every cooldown
    best_dps: float
    damage_score: float
    reach: float
    startup: float
    utility: float
    total: float
    utility_rows: List[UtilityRow]


@dataclass
class Check:
    id: Optional[int]
    label: str
    passed: Optional[bool]  # None = not applicable
    detail: str


@dataclass
class DesignResult:
    weapon: Weapon
    evaluation: Evaluation
    tier: Tier
    target: float
    crit_gain: float
    calc: Dict[str, float]
    checks: List[Check]
    advisories: List[Check]

    @property
    def shippable(self) -> bool:
        return all(c.passed is not False for c in self.checks)


# --------------------------------------------------------------------------
# The formulas
# --------------------------------------------------------------------------


def reach_points(cfg: Config, m1_range: float, m1_width: float) -> float:
    """Reach = 0.25 x (how much bigger or smaller the M1 box is than the Sword's, in %)."""
    k = cfg.k
    box = 100.0 * (m1_range / k["sword_range"] + m1_width / k["sword_width"]) / 2.0
    return k["reach_weight"] * (box - 100.0)


def startup_points(cfg: Config, hit_window_start: float, speedup_applied: bool = True) -> float:
    """Startup = -0.15 x (how much slower the hit window opens than the Sword's, in %)."""
    k = cfg.k
    speed = k["tier_speedup"]
    own = hit_window_start * (speed if speedup_applied else 1.0)
    base = k["sword_hit_window_start"] * speed
    return -k["startup_weight"] * (100.0 * own / base - 100.0)


def utility_rows(
    cfg: Config,
    effects: Dict[str, float],
    draft_effects: Sequence[Tuple[str, float]] = (),
) -> List[UtilityRow]:
    rows: List[UtilityRow] = []
    for eid, amount in effects.items():
        e = cfg.effect(eid)
        if amount < 0:
            raise ModelError("Effect amount for '%s' cannot be negative." % eid)
        if e.kind == "flat":
            detail = "flat"
        else:
            detail = "%g %s x %g points each" % (amount, e.unit, e.value)
        rows.append(UtilityRow(e.name, detail, e.points(amount), e.agreed))
    for name, points in draft_effects:
        rows.append(UtilityRow(name, "DRAFT value entered by the designer", float(points), False))
    return rows


def evaluate(cfg: Config, w: Weapon) -> Evaluation:
    """Weapon numbers in -> Power Score out."""
    k = cfg.k
    speed = k["tier_speedup"] if w.tier_speedup else 1.0
    n = k["string_m1_count"]
    cooldown = k["crit_cooldown"]

    string_damage = n * w.m1 + w.finisher
    string_time = (n * w.swing_gap + w.recovery) * speed
    if string_time <= 0:
        raise ModelError("Swing gap and recovery must add up to more than zero.")
    m1_dps = string_damage / string_time
    crit_dps = (m1_dps * (cooldown - w.crit_lock) + w.critical) / cooldown
    best = max(m1_dps, crit_dps)

    damage = 100.0 * best / k["sword_baseline_dps"]
    reach = reach_points(cfg, w.m1_range, w.m1_width)
    startup = startup_points(cfg, w.hit_window_start, w.tier_speedup)
    rows = utility_rows(cfg, w.effects, w.draft_effects)
    utility = sum(r.points for r in rows)

    return Evaluation(
        string_damage=string_damage,
        string_time=string_time,
        m1_dps=m1_dps,
        crit_dps=crit_dps,
        best_dps=best,
        damage_score=damage,
        reach=reach,
        startup=startup,
        utility=utility,
        total=damage + reach + startup + utility,
        utility_rows=rows,
    )


def describe_band(cfg: Config, score: float) -> str:
    for t in cfg.tiers:
        if t.low <= score <= t.high:
            return t.name
    if score < cfg.tiers[0].low:
        return "below the %s band" % cfg.tiers[0].name
    if score > cfg.tiers[-1].high:
        return "above the %s band" % cfg.tiers[-1].name
    for a, b in zip(cfg.tiers, cfg.tiers[1:]):
        if a.high < score < b.low:
            return "between %s and %s" % (a.name, b.name)
    return "unknown"


# --------------------------------------------------------------------------
# Guardrails
# --------------------------------------------------------------------------


def check_guardrails(cfg: Config, w: Weapon, ev: Evaluation) -> List[Check]:
    g = cfg.k["guardrails"]
    checks: List[Check] = []

    checks.append(
        Check(
            1,
            "M1 box no larger than %g x %g" % (g["max_m1_range"], g["max_m1_width"]),
            w.m1_range <= g["max_m1_range"] and w.m1_width <= g["max_m1_width"],
            "yours is %g x %g" % (w.m1_range, w.m1_width),
        )
    )
    checks.append(
        Check(
            2,
            "Hit window start no later than %g s" % g["max_hit_window_start"],
            w.hit_window_start <= g["max_hit_window_start"],
            "yours is %g s" % w.hit_window_start,
        )
    )

    conflicts = []
    for eid in w.effects:
        for other in cfg.effect(eid).exclusive_with:
            if other in w.effects and (other, eid) not in conflicts:
                conflicts.append((eid, other))
    checks.append(
        Check(
            3,
            "Only one of guardbreak or unparryable",
            not conflicts,
            "conflict: " + ", ".join("%s + %s" % c for c in conflicts) if conflicts else "no conflict",
        )
    )

    if w.tier:
        t = cfg.tier(w.tier)
        inside = t.low <= ev.total <= t.high
        checks.append(
            Check(
                4,
                "Score inside the chosen band",
                inside,
                "score %.1f, %s band %g-%g" % (ev.total, t.name, t.low, t.high),
            )
        )
    else:
        checks.append(Check(4, "Score inside the chosen band", None, "no tier chosen"))

    unagreed = [r.name for r in ev.utility_rows if not r.agreed]
    checks.append(
        Check(
            5,
            "Every effect has an agreed Utility value",
            not unagreed,
            "not yet agreed: " + ", ".join(unagreed) if unagreed else "all agreed",
        )
    )
    return checks


def advisories(cfg: Config, w: Weapon, ev: Evaluation) -> List[Check]:
    """Extra sanity checks that are not in the five guardrails."""
    out: List[Check] = []
    needed = ev.m1_dps * w.crit_lock
    out.append(
        Check(
            None,
            "Critical out-damages the M1s it replaces",
            w.critical > needed,
            "Critical %.1f vs %.1f of M1 damage during its %.2f s lock" % (w.critical, needed, w.crit_lock),
        )
    )
    a = cfg.k["advisory"]
    out.append(
        Check(
            None,
            "Damage score in a sensible range (%g-%g)" % (a["min_damage_score"], a["max_damage_score"]),
            a["min_damage_score"] <= ev.damage_score <= a["max_damage_score"],
            "damage score is %.1f" % ev.damage_score,
        )
    )
    if w.tier:
        t = cfg.tier(w.tier)
        if t.id == "starter":
            out.append(
                Check(
                    None,
                    "Starter weapons have no special effects",
                    not (w.effects or w.draft_effects),
                    "tier rule: " + t.rule,
                )
            )
    return out


# --------------------------------------------------------------------------
# Design (the 8 steps)
# --------------------------------------------------------------------------


def resolve_target(tier: Tier, spec) -> float:
    """spec: None/'mid' -> middle of the band, 'low'/'high' -> 1 point inside the edge, or a number."""
    if spec is None or str(spec).lower() == "mid":
        return tier.target
    text = str(spec).lower()
    if text == "low":
        return tier.low + 1.0
    if text == "high":
        return tier.high - 1.0
    try:
        value = float(spec)
    except ValueError:
        raise ModelError("Target must be mid, low, high or a number, not '%s'." % spec)
    if not (tier.low <= value <= tier.high):
        raise ModelError(
            "Target %g is outside the %s band (%g-%g)." % (value, tier.name, tier.low, tier.high)
        )
    return value


def design(
    cfg: Config,
    *,
    name: str,
    tier,
    target: float,
    preset: Dict[str, float],
    effects: Optional[Dict[str, float]] = None,
    draft_effects: Sequence[Tuple[str, float]] = (),
    crit_gain: Optional[float] = None,
) -> DesignResult:
    """Tier + role + effects in -> damage numbers out (steps 1-7; guardrails are step 8)."""
    k = cfg.k
    tier_obj = tier if isinstance(tier, Tier) else cfg.tier(tier)
    if not (tier_obj.low <= target <= tier_obj.high):
        raise ModelError(
            "Target %g is outside the %s band (%g-%g)." % (target, tier_obj.name, tier_obj.low, tier_obj.high)
        )
    gain = k["default_crit_gain"] if crit_gain is None else float(crit_gain)
    if not (0.0 < gain <= 0.5):
        raise ModelError("Critical gain must be above 0 and at most 0.5 (50%).")
    missing = [key for key in PRESET_KEYS if key not in preset]
    if missing:
        raise ModelError("Missing role numbers: " + ", ".join(missing))

    effects = dict(effects or {})
    n = k["string_m1_count"]
    speed = k["tier_speedup"]
    cooldown = k["crit_cooldown"]

    # Step 3: reach, startup and utility, subtracted from the target.
    reach = reach_points(cfg, preset["m1_range"], preset["m1_width"])
    startup = startup_points(cfg, preset["hit_window_start"], True)
    rows = utility_rows(cfg, effects, draft_effects)
    utility = sum(r.points for r in rows)
    damage_score = target - (reach + startup + utility)

    # Step 4: damage score -> DPS with Crit.
    dps_with_crit = damage_score * cfg.dps_per_point
    # Step 5: take the Critical gain back out to get M1 DPS.
    m1_dps = dps_with_crit / (1.0 + gain)
    # Step 6: string damage, split into 3 M1s and a finisher.
    string_time = (n * preset["swing_gap"] + preset["recovery"]) * speed
    string_damage = m1_dps * string_time
    ratio = preset["finisher_ratio"]
    m1_raw = string_damage / (n + ratio)
    fin_raw = m1_raw * ratio
    # Step 7: Critical damage.
    crit_extra = cooldown * gain
    crit_raw = m1_dps * (preset["crit_lock"] + crit_extra)

    m1, fin, crit = round(m1_raw, 1), round(fin_raw, 1), round(crit_raw, 1)
    if min(m1, fin, crit) <= 0:
        raise ModelError(
            "These choices leave no damage budget (damage score %.1f). Pick a higher tier or cheaper effects."
            % damage_score
        )

    weapon = Weapon(
        name=name,
        m1=m1,
        finisher=fin,
        critical=crit,
        swing_gap=preset["swing_gap"],
        recovery=preset["recovery"],
        hit_window_start=preset["hit_window_start"],
        crit_lock=preset["crit_lock"],
        m1_range=preset["m1_range"],
        m1_width=preset["m1_width"],
        critical_hits=int(preset["critical_hits"]),
        tier=tier_obj.id,
        tier_speedup=True,
        effects=effects,
        draft_effects=list(draft_effects),
    )
    ev = evaluate(cfg, weapon)
    calc = {
        "target": target,
        "reach": reach,
        "startup": startup,
        "utility": utility,
        "damage_score": damage_score,
        "dps_with_crit": dps_with_crit,
        "m1_dps": m1_dps,
        "string_time": string_time,
        "string_damage": string_damage,
        "m1_raw": m1_raw,
        "finisher_raw": fin_raw,
        "crit_extra": crit_extra,
        "critical_raw": crit_raw,
    }
    return DesignResult(
        weapon=weapon,
        evaluation=ev,
        tier=tier_obj,
        target=target,
        crit_gain=gain,
        calc=calc,
        checks=check_guardrails(cfg, weapon, ev),
        advisories=advisories(cfg, weapon, ev),
    )


# --------------------------------------------------------------------------
# Rosters
# --------------------------------------------------------------------------


def load_roster(cfg: Config, which: str = "proposed") -> List[Tuple[Weapon, Evaluation]]:
    path = cfg.data_dir / ("roster_%s.json" % which)
    weapons = [Weapon.from_dict(d) for d in _read(path)["weapons"]]
    return [(w, evaluate(cfg, w)) for w in weapons]
