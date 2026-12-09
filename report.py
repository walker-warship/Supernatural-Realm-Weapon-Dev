"""Turns model results into plain-text sheets. ASCII only, so it prints on any console."""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

from .model import (
    Check,
    Config,
    DesignResult,
    Evaluation,
    Weapon,
    describe_band,
)

WIDTH = 72
FOOTER = (
    "Calculated from the Power Score model, not playtested.\n"
    "Step 8 still applies: playtest the weapon before it ships."
)


def rule(char: str = "-") -> str:
    return char * WIDTH


def dots(label: str, value: str, width: int = 28) -> str:
    return "  %s %s %s" % (label, "." * max(2, width - len(label)), value)


def table(headers: Sequence[str], rows: Sequence[Sequence[str]], aligns: Optional[str] = None) -> str:
    """Simple fixed-width table. aligns: one char per column, 'l' or 'r'."""
    aligns = aligns or "l" * len(headers)
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(str(cell)))

    def line(cells):
        out = []
        for i, cell in enumerate(cells):
            s = str(cell)
            out.append(s.rjust(widths[i]) if aligns[i] == "r" else s.ljust(widths[i]))
        return "  " + "  ".join(out).rstrip()

    parts = [line(headers), "  " + "  ".join("-" * w for w in widths)]
    parts.extend(line(r) for r in rows)
    return "\n".join(parts)


def sg(x: float) -> str:
    """Signed, one decimal, never '-0.0'."""
    return "%+.1f" % (round(x, 1) + 0.0)


def _status(c: Check) -> str:
    if c.passed is None:
        return "N/A "
    return "PASS" if c.passed else "FAIL"


# --------------------------------------------------------------------------
# Reference lists
# --------------------------------------------------------------------------


def effects_text(cfg: Config) -> str:
    lines = [
        "EFFECT SCORE (Utility): what each effect costs",
        rule(),
        "  Utility points are taken out of the weapon's damage budget.",
        "  Every +1.0 Utility = about %.2f less DPS with Crit." % cfg.dps_per_point,
        "",
    ]
    rows = []
    for e in cfg.effect_list:
        pts = "%+g flat" % e.value if e.kind == "flat" else "%+g per 1 %s" % (e.value, e.unit)
        rows.append((e.name, pts, "agreed" if e.agreed else "DRAFT"))
    lines.append(table(("Effect", "Points", "Status"), rows))
    lines.append("")
    for e in cfg.effect_list:
        if e.exclusive_with:
            others = ", ".join(cfg.effect(x).name for x in e.exclusive_with)
            lines.append("  %s cannot be combined with: %s (guardrail 3)." % (e.name, others))
    lines.append("  New effects need an agreed value before a weapon using them can ship (guardrail 5).")
    lines.append("  To add one, edit weapon_balance/data/effects.json (see README).")
    return "\n".join(lines)


def tiers_text(cfg: Config) -> str:
    rows = [
        (t.name, "%g-%g" % (t.low, t.high), "%g" % t.target, t.how, t.rule) for t in cfg.tiers
    ]
    return "TIERS\n%s\n%s" % (
        rule(),
        table(("Tier", "Score band", "Aim for", "How you get it", "Design rule"), rows),
    )


def archetypes_text(cfg: Config) -> str:
    rows = []
    for a in cfg.archetypes:
        rows.append((a.name, a.example, a.wins_through, a.gives_up))
    return "ROLES\n%s\n%s" % (rule(), table(("Role", "Like", "Wins through", "Gives up"), rows))


# --------------------------------------------------------------------------
# Design sheet
# --------------------------------------------------------------------------


def _utility_lines(ev: Evaluation) -> List[str]:
    if not ev.utility_rows:
        return ["  No effects. Utility = 0.0"]
    lines = []
    for r in ev.utility_rows:
        flag = "" if r.agreed else "   <-- DRAFT, not agreed"
        lines.append("  %-24s %5s   (%s)%s" % (r.name, sg(r.points), r.detail, flag))
    lines.append("  %-24s %5s" % ("Utility total", sg(ev.utility)))
    return lines


def roster_position_text(
    cfg: Config, this: Weapon, ev: Evaluation, roster: Sequence[Tuple[Weapon, Evaluation]]
) -> str:
    entries = [(w.name, w.tier or "-", e.total, e.crit_dps, False) for w, e in roster]
    entries.append((this.name, this.tier or "-", ev.total, ev.crit_dps, True))
    entries.sort(key=lambda x: -x[2])
    rows = []
    for name, tier, score, dps, mine in entries:
        rows.append(
            (("> " if mine else "  ") + name, tier, "%.1f" % score, "%.1f" % dps, "<- this design" if mine else "")
        )
    return "WHERE IT SITS (proposed roster, by Power Score)\n%s\n%s" % (
        rule(),
        table(("Weapon", "Tier", "Score", "DPS w/ Crit", "Note"), rows, "llrrl"),
    )


def design_text(
    cfg: Config,
    res: DesignResult,
    role_name: str,
    roster: Optional[Sequence[Tuple[Weapon, Evaluation]]] = None,
) -> str:
    w, ev, c, k = res.weapon, res.evaluation, res.calc, cfg.k
    t = res.tier
    n = k["string_m1_count"]
    pct = int(round(res.crit_gain * 100))

    out: List[str] = []
    out.append(rule("="))
    out.append("WEAPON DESIGN SHEET: %s" % w.name)
    out.append("Tier: %s (band %g-%g)   Role: %s" % (t.name, t.low, t.high, role_name))
    out.append(rule("="))
    out.append("")

    out.append("SOLVED STATS (400 stat points, Tier 7)")
    out.append(rule())
    out.append(dots("M1 damage", "%.1f" % w.m1))
    out.append(dots("Finisher damage", "%.1f" % w.finisher))
    if w.critical_hits > 1:
        out.append(
            dots("Critical damage", "%.1f   (%d hits, about %.1f each)" % (w.critical, w.critical_hits, w.critical / w.critical_hits))
        )
    else:
        out.append(dots("Critical damage", "%.1f" % w.critical))
    out.append(dots("Swing gap", "%.2f s" % w.swing_gap))
    out.append(dots("Recovery", "%.2f s" % w.recovery))
    out.append(dots("Hit window starts", "%.2f s" % w.hit_window_start))
    out.append(dots("Critical lock", "%.2f s" % w.crit_lock))
    out.append(dots("M1 box (range x width)", "%g x %g studs" % (w.m1_range, w.m1_width)))
    out.append(dots("DPS (M1 string)", "%.1f" % ev.m1_dps))
    out.append(dots("DPS with Crit", "%.1f" % ev.crit_dps))
    ref = k["sword_reference_damage"]
    out.append(
        dots(
            "Versus today's Sword",
            "M1 x%.2f, Finisher x%.2f, Critical x%.2f" % (w.m1 / ref["m1"], w.finisher / ref["finisher"], w.critical / ref["critical"]),
        )
    )
    out.append("")

    out.append("EFFECT SCORE (Utility)")
    out.append(rule())
    out.extend(_utility_lines(ev))
    out.append("  Each Utility point costs about %.2f DPS." % cfg.dps_per_point)
    out.append("")

    out.append("HOW THIS WAS SOLVED")
    out.append(rule())
    out.append("  1. Target score ........ %g (aim: middle of the %s band, %g-%g)" % (res.target, t.name, t.low, t.high))
    out.append(
        "  2. Role ................ %s: swing gap %.2f s, recovery %.2f s, hit window %.2f s, box %g x %g"
        % (role_name, w.swing_gap, w.recovery, w.hit_window_start, w.m1_range, w.m1_width)
    )
    adj = c["reach"] + c["startup"] + c["utility"]
    out.append("  3. Reach %s, Startup %s, Utility %s = %s" % (sg(c["reach"]), sg(c["startup"]), sg(c["utility"]), sg(adj)))
    out.append("     Damage score = %.1f - (%s) = %.1f" % (res.target, sg(adj), c["damage_score"]))
    out.append("  4. DPS with Crit = %.1f x %.3f = %.2f" % (c["damage_score"], cfg.dps_per_point, c["dps_with_crit"]))
    out.append("  5. M1 DPS = %.2f / %.2f = %.2f   (Critical gain %d%%)" % (c["dps_with_crit"], 1 + res.crit_gain, c["m1_dps"], pct))
    out.append(
        "  6. String time = (%d x %.2f + %.2f) x %.2f = %.3f s"
        % (n, w.swing_gap, w.recovery, k["tier_speedup"], c["string_time"])
    )
    out.append(
        "     String damage = %.2f x %.3f = %.1f, split into %d M1s + a finisher (finisher = %.2f x M1)"
        % (c["m1_dps"], c["string_time"], c["string_damage"], n, c["finisher_raw"] / c["m1_raw"])
    )
    out.append("     -> M1 %.1f, Finisher %.1f" % (w.m1, w.finisher))
    out.append(
        "  7. Critical = %.2f x (%.2f + %.2f) = %.1f   (%.2f = %g s cooldown x %d%%)"
        % (c["m1_dps"], w.crit_lock, c["crit_extra"], c["critical_raw"], c["crit_extra"], k["crit_cooldown"], pct)
    )
    out.append("  8. Guardrails and playtest (below)")
    out.append("")
    out.append(
        "  Score after rounding stats to 0.1: %.1f   (target %g, %s)" % (ev.total, res.target, describe_band(cfg, ev.total))
    )
    out.append("")

    out.append("GUARDRAILS")
    out.append(rule())
    for chk in res.checks:
        out.append("  [%s] %d. %s - %s" % (_status(chk), chk.id, chk.label, chk.detail))
    out.append("")
    if res.advisories:
        out.append("EXTRA SANITY CHECKS")
        out.append(rule())
        for chk in res.advisories:
            out.append("  [%s] %s - %s" % (_status(chk), chk.label, chk.detail))
        out.append("")

    if res.shippable:
        out.append("RESULT: all five guardrails pass. Ready to playtest.")
    else:
        failed = [str(c_.id) for c_ in res.checks if c_.passed is False]
        out.append("RESULT: NOT READY. Guardrail(s) failed: %s." % ", ".join(failed))
    out.append("")

    if roster:
        out.append(roster_position_text(cfg, w, ev, roster))
        out.append("")
    out.append(FOOTER)
    return "\n".join(out)


# --------------------------------------------------------------------------
# Evaluate / roster
# --------------------------------------------------------------------------


def evaluation_text(cfg: Config, w: Weapon, ev: Evaluation, checks: Sequence[Check], adv: Sequence[Check]) -> str:
    out = [rule("="), "POWER SCORE: %s" % w.name, rule("=")]
    out.append(dots("M1 DPS", "%.1f" % ev.m1_dps))
    out.append(dots("DPS with Crit", "%.1f" % ev.crit_dps))
    out.append(dots("Damage score", "%.1f" % ev.damage_score))
    out.append(dots("Reach", sg(ev.reach)))
    out.append(dots("Startup", sg(ev.startup)))
    out.append(dots("Utility (effects)", sg(ev.utility)))
    out.append(dots("POWER SCORE", "%.1f   (%s)" % (ev.total, describe_band(cfg, ev.total))))
    out.append("")
    out.append("EFFECT SCORE (Utility)")
    out.append(rule())
    out.extend(_utility_lines(ev))
    out.append("")
    out.append("GUARDRAILS")
    out.append(rule())
    for chk in checks:
        out.append("  [%s] %s - %s" % (_status(chk), chk.label, chk.detail))
    if adv:
        out.append("")
        out.append("EXTRA SANITY CHECKS")
        out.append(rule())
        for chk in adv:
            out.append("  [%s] %s - %s" % (_status(chk), chk.label, chk.detail))
    out.append("")
    out.append(FOOTER)
    return "\n".join(out)


def roster_text(cfg: Config, roster: Sequence[Tuple[Weapon, Evaluation]], title: str) -> str:
    rows = []
    for w, e in roster:
        band = describe_band(cfg, e.total)
        fit = ""
        if w.tier:
            t = cfg.tier(w.tier)
            fit = "ok" if t.low <= e.total <= t.high else "OUTSIDE %s band" % t.name
        rows.append(
            (
                w.name,
                w.tier or "-",
                "%.1f" % e.m1_dps,
                "%.1f" % e.crit_dps,
                "%.1f" % e.damage_score,
                sg(e.reach),
                sg(e.startup),
                sg(e.utility),
                "%.1f" % e.total,
                band,
                fit,
            )
        )
    headers = ("Weapon", "Tier", "M1 DPS", "w/ Crit", "Damage", "Reach", "Startup", "Utility", "Score", "Lands in", "Fit")
    return "%s\n%s\n%s" % (title, rule(), table(headers, rows, "llrrrrrrrll"))
