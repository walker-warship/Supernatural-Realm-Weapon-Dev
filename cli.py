"""Command line and step-by-step wizard.

    python weapon_designer.py                 # guided design (asks questions)
    python weapon_designer.py design --tier epic --role precision --bleed 8
    python weapon_designer.py evaluate examples/example_weapon.json
    python weapon_designer.py roster
    python weapon_designer.py effects | tiers | roles
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

from . import report
from .model import (
    Config,
    ModelError,
    PRESET_KEYS,
    Weapon,
    advisories,
    check_guardrails,
    design,
    evaluate,
    load_roster,
    resolve_target,
)

PRESET_PROMPTS = {
    "swing_gap": "Swing gap between M1s (seconds, before Tier speed-up)",
    "recovery": "Recovery after the finisher (seconds)",
    "hit_window_start": "Hit window starts at (seconds)",
    "crit_lock": "Critical lock time (seconds)",
    "m1_range": "M1 box range (studs)",
    "m1_width": "M1 box width (studs)",
    "finisher_ratio": "Finisher damage as a share of one M1 (1.00 = same)",
    "critical_hits": "Number of Critical hits (information only)",
}

# command-line flag -> preset key
PRESET_FLAGS = {
    "gap": "swing_gap",
    "recovery": "recovery",
    "hit_window": "hit_window_start",
    "crit_lock": "crit_lock",
    "range": "m1_range",
    "width": "m1_width",
    "finisher_ratio": "finisher_ratio",
    "crit_hits": "critical_hits",
}


# --------------------------------------------------------------------------
# Prompt helpers
# --------------------------------------------------------------------------


def ask_text(prompt: str, default: str = "") -> str:
    suffix = " [%s]" % default if default else ""
    answer = input("%s%s: " % (prompt, suffix)).strip()
    return answer or default


def ask_yes_no(prompt: str, default: bool = False) -> bool:
    hint = "Y/n" if default else "y/N"
    while True:
        answer = input("%s [%s]: " % (prompt, hint)).strip().lower()
        if not answer:
            return default
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("  Please answer y or n.")


def ask_float(prompt: str, default: float, low: Optional[float] = None, high: Optional[float] = None) -> float:
    while True:
        answer = input("%s [%g]: " % (prompt, default)).strip()
        if not answer:
            return default
        try:
            value = float(answer)
        except ValueError:
            print("  Please type a number.")
            continue
        if low is not None and value < low:
            print("  Must be at least %g." % low)
            continue
        if high is not None and value > high:
            print("  Must be at most %g." % high)
            continue
        return value


def ask_choice(title: str, options: Sequence[Tuple[str, str, str]], default: Optional[int] = None) -> int:
    """options: (id, label, detail). Accepts the number or the id/name. Returns the index."""
    print(title)
    for i, (_id, label, detail) in enumerate(options, 1):
        print("  %2d. %-18s %s" % (i, label, detail))
    hint = " [%d]" % default if default else ""
    while True:
        answer = input("Choose 1-%d%s: " % (len(options), hint)).strip().lower()
        if not answer and default:
            return default - 1
        if answer.isdigit() and 1 <= int(answer) <= len(options):
            return int(answer) - 1
        for i, (oid, label, _d) in enumerate(options):
            if answer in (oid.lower(), label.lower()):
                return i
        print("  Please type one of the numbers.")


# --------------------------------------------------------------------------
# Wizard pieces
# --------------------------------------------------------------------------


def wizard_tier(cfg: Config):
    options = [
        (t.id, t.name, "score %g-%g  |  %s" % (t.low, t.high, t.how)) for t in cfg.tiers
    ]
    print()
    return cfg.tiers[ask_choice("STEP 1: What tier is this weapon?", options)]


def wizard_archetype(cfg: Config, tier):
    options = []
    for a in cfg.archetypes:
        tag = "  (usual for this tier)" if tier.id in a.typical_tiers else ""
        options.append((a.id, a.name, "like %s: %s%s" % (a.example, a.summary, tag)))
    print()
    return cfg.archetypes[ask_choice("STEP 2: What role does it play?", options)]


def wizard_effects(cfg: Config) -> Tuple[Dict[str, float], List[Tuple[str, float]]]:
    print()
    print("STEP 3: Effects. This is the effect score (Utility). It is disclosed here")
    print("because it is subtracted from the damage budget before damage is solved.")
    print()
    print(report.effects_text(cfg))
    print()
    chosen: Dict[str, float] = {}
    for e in cfg.effect_list:
        blocked = [cfg.effect(x).name for x in e.exclusive_with if x in chosen]
        if blocked:
            print("  Skipping %s: it cannot be combined with %s." % (e.name, ", ".join(blocked)))
            continue
        if e.kind == "flat":
            if ask_yes_no("Add '%s' (%+g points)?" % (e.name, e.value), False):
                chosen[e.id] = 1.0
        else:
            amount = ask_float(
                "How much '%s'? (%g points per 1 %s, 0 for none)" % (e.name, e.value, e.unit), 0.0, 0.0, 100.0
            )
            if amount > 0:
                chosen[e.id] = amount
    drafts: List[Tuple[str, float]] = []
    while ask_yes_no("Add an effect that is not on the list (draft value)?", False):
        name = ask_text("  Effect name")
        if not name:
            break
        points = ask_float("  Draft Utility points for '%s'" % name, 0.0)
        drafts.append((name, points))
        print("  Added as a DRAFT. It must get an agreed value before the weapon can ship.")
    return chosen, drafts


def wizard_preset(cfg: Config, arch, force: bool) -> Dict[str, float]:
    preset = dict(arch.preset)
    print()
    print("STEP 4: Role numbers for %s (from the proposed roster):" % arch.name)
    for key in PRESET_KEYS:
        print("    %-52s %g" % (PRESET_PROMPTS[key], preset[key]))
    if force or not ask_yes_no("Keep these numbers?", True):
        for key in PRESET_KEYS:
            if key == "critical_hits":
                preset[key] = int(ask_float(PRESET_PROMPTS[key], preset[key], 1, 99))
            else:
                preset[key] = ask_float(PRESET_PROMPTS[key], preset[key], 0.0)
    return preset


def wizard_target(tier) -> float:
    print()
    options = [
        ("mid", "Middle", "%g (recommended)" % tier.target),
        ("low", "Low end", "%g" % (tier.low + 1)),
        ("high", "High end", "%g" % (tier.high - 1)),
        ("custom", "Type a number", "anything from %g to %g" % (tier.low, tier.high)),
    ]
    idx = ask_choice("STEP 5: Where in the %s band (%g-%g) should it land?" % (tier.name, tier.low, tier.high), options, 1)
    if idx == 0:
        return tier.target
    if idx == 1:
        return tier.low + 1.0
    if idx == 2:
        return tier.high - 1.0
    return ask_float("Target score", tier.target, tier.low, tier.high)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "weapon"


def save_design(cfg: Config, res, role_name: str, text: str, target_path: str) -> List[Path]:
    path = Path(target_path)
    if path.suffix:  # a file name was given: use it as the base name
        base = path.with_suffix("")
    else:
        path.mkdir(parents=True, exist_ok=True)
        base = path / _slug(res.weapon.name)
    base.parent.mkdir(parents=True, exist_ok=True)

    data = res.weapon.to_dict()
    data["design_notes"] = {
        "role": role_name,
        "target_score": res.target,
        "power_score": round(res.evaluation.total, 2),
        "critical_gain": res.crit_gain,
        "all_guardrails_pass": res.shippable,
        "note": "Calculated from the Power Score model, not playtested.",
    }
    json_path = base.with_suffix(".json")
    md_path = base.with_suffix(".md")
    json_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    md_path.write_text("# %s\n\n```text\n%s\n```\n" % (res.weapon.name, text), encoding="utf-8")
    return [json_path, md_path]


def _parse_effect_flag(raw: str) -> Tuple[str, float]:
    if "=" in raw:
        eid, amount = raw.split("=", 1)
        return eid.strip(), float(amount)
    return raw.strip(), 1.0


def _parse_draft_flag(raw: str) -> Tuple[str, float]:
    if "=" not in raw:
        raise ModelError("--draft-effect needs the form Name=points, for example Knockback=2.5")
    name, points = raw.rsplit("=", 1)
    return name.strip(), float(points)


def cmd_design(args, cfg: Config) -> int:
    needs_wizard = not (args.tier and args.role)

    if needs_wizard:
        print(report.rule("="))
        print("TSR WEAPON DESIGNER")
        print("Pick a tier and a role; the tool solves the damage numbers.")
        print("Press Enter to accept a [default]. Ctrl+C to quit.")
        print(report.rule("="))

    name = args.name or (ask_text("Weapon name", "New Weapon") if needs_wizard else "New Weapon")
    tier = cfg.tier(args.tier) if args.tier else wizard_tier(cfg)
    arch = cfg.archetype(args.role) if args.role else wizard_archetype(cfg, tier)

    # effects
    effects: Dict[str, float] = {}
    drafts: List[Tuple[str, float]] = []
    effect_flags = (
        args.effect or args.guardbreak or args.unparryable or args.bleed is not None or args.draft_effect
    )
    if args.guardbreak:
        effects["guardbreak_crit"] = 1.0
    if args.unparryable:
        effects["unparryable_crit"] = 1.0
    if args.bleed is not None and args.bleed > 0:
        effects["bleed"] = args.bleed
    for raw in args.effect or []:
        eid, amount = _parse_effect_flag(raw)
        effects[eid] = amount
    for raw in args.draft_effect or []:
        drafts.append(_parse_draft_flag(raw))
    if needs_wizard and not (effect_flags or args.no_effects):
        effects, drafts = wizard_effects(cfg)

    # role numbers
    overrides = {
        key: getattr(args, flag) for flag, key in PRESET_FLAGS.items() if getattr(args, flag) is not None
    }
    if needs_wizard and not overrides:
        preset = wizard_preset(cfg, arch, force=(arch.id == "custom"))
    else:
        preset = dict(arch.preset)
        preset.update(overrides)

    # target
    if args.target is not None:
        target = resolve_target(tier, args.target)
    elif needs_wizard:
        target = wizard_target(tier)
    else:
        target = tier.target

    res = design(
        cfg,
        name=name,
        tier=tier,
        target=target,
        preset=preset,
        effects=effects,
        draft_effects=drafts,
        crit_gain=args.crit_gain,
    )

    if args.json:
        data = res.weapon.to_dict()
        data["design_notes"] = {
            "role": arch.name,
            "target_score": res.target,
            "power_score": round(res.evaluation.total, 2),
            "all_guardrails_pass": res.shippable,
        }
        print(json.dumps(data, indent=2))
    else:
        text = report.design_text(cfg, res, arch.name, load_roster(cfg, "proposed"))
        if needs_wizard:
            print()
        print(text)
        if args.save:
            written = save_design(cfg, res, arch.name, text, args.save)
            print("\nSaved: " + ", ".join(str(p) for p in written))
        elif needs_wizard and ask_yes_no("\nSave this design sheet to the designs/ folder?", True):
            written = save_design(cfg, res, arch.name, text, str(Path.cwd() / "designs"))
            print("Saved: " + ", ".join(str(p) for p in written))
    if args.json and args.save:
        text = report.design_text(cfg, res, arch.name, load_roster(cfg, "proposed"))
        save_design(cfg, res, arch.name, text, args.save)
    return 0


def cmd_evaluate(args, cfg: Config) -> int:
    path = Path(args.file)
    if not path.exists():
        raise ModelError("File not found: %s" % path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as err:
        raise ModelError("%s is not valid JSON: %s" % (path, err))
    if "weapon" in data and isinstance(data["weapon"], dict):
        data = data["weapon"]
    weapon = Weapon.from_dict(data)
    if args.tier:
        weapon.tier = cfg.tier(args.tier).id
    ev = evaluate(cfg, weapon)
    checks = check_guardrails(cfg, weapon, ev)
    print(report.evaluation_text(cfg, weapon, ev, checks, advisories(cfg, weapon, ev)))
    return 0 if all(c.passed is not False for c in checks) else 1


def cmd_roster(args, cfg: Config) -> int:
    which = "current" if args.current else "proposed"
    title = (
        "TODAY'S ROSTER (live game, 400 points, Tier 7)"
        if args.current
        else "PROPOSED ROSTER (Combat Rebalance Proposal, 400 points, Tier 7)"
    )
    print(report.roster_text(cfg, load_roster(cfg, which), title))
    print()
    print(report.FOOTER)
    return 0


def cmd_effects(args, cfg: Config) -> int:
    print(report.effects_text(cfg))
    return 0


def cmd_tiers(args, cfg: Config) -> int:
    print(report.tiers_text(cfg))
    return 0


def cmd_roles(args, cfg: Config) -> int:
    print(report.archetypes_text(cfg))
    return 0


# --------------------------------------------------------------------------
# Entry point
# --------------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="weapon_designer.py",
        description="TSR weapon designer: picks tier + role + effects and solves balanced damage numbers.",
    )
    sub = p.add_subparsers(dest="command")

    d = sub.add_parser("design", help="design a weapon (guided if you leave out --tier or --role)")
    d.add_argument("--name", help="weapon name")
    d.add_argument("--tier", help="starter, common, rare, epic, legendary or soulbound")
    d.add_argument("--role", help="role id, see the 'roles' command (for example speed, heavy, precision)")
    d.add_argument("--target", help="mid (default), low, high, or a number inside the tier band")
    d.add_argument("--guardbreak", action="store_true", help="Critical guardbreaks")
    d.add_argument("--unparryable", action="store_true", help="Critical cannot be parried")
    d.add_argument("--bleed", type=float, help="bleed percentage, for example 8")
    d.add_argument("--effect", action="append", metavar="ID[=AMOUNT]", help="any effect from effects.json (repeatable)")
    d.add_argument("--draft-effect", action="append", metavar="NAME=POINTS", help="an effect with a draft value (repeatable)")
    d.add_argument("--no-effects", action="store_true", help="skip the effects question in guided mode")
    d.add_argument("--crit-gain", type=float, help="how much a Critical on cooldown adds to DPS (default 0.06)")
    d.add_argument("--gap", type=float, help="override the role's swing gap (s)")
    d.add_argument("--recovery", type=float, help="override recovery (s)")
    d.add_argument("--hit-window", type=float, help="override hit window start (s)")
    d.add_argument("--crit-lock", type=float, help="override Critical lock time (s)")
    d.add_argument("--range", type=float, help="override M1 box range (studs)")
    d.add_argument("--width", type=float, help="override M1 box width (studs)")
    d.add_argument("--finisher-ratio", type=float, help="override finisher / M1 ratio")
    d.add_argument("--crit-hits", type=int, help="override number of Critical hits (info only)")
    d.add_argument("--json", action="store_true", help="print the weapon as JSON instead of the sheet")
    d.add_argument("--save", metavar="PATH", help="save .json and .md (a folder, or a file name)")
    d.set_defaults(func=cmd_design)

    e = sub.add_parser("evaluate", help="score an existing weapon from a JSON file")
    e.add_argument("file", help="weapon JSON (see examples/example_weapon.json)")
    e.add_argument("--tier", help="check the score against this tier's band")
    e.set_defaults(func=cmd_evaluate)

    r = sub.add_parser("roster", help="Power Score of every weapon")
    r.add_argument("--current", action="store_true", help="show today's live numbers instead of the proposal")
    r.set_defaults(func=cmd_roster)

    sub.add_parser("effects", help="show the effect score (Utility) table").set_defaults(func=cmd_effects)
    sub.add_parser("tiers", help="show tiers and score bands").set_defaults(func=cmd_tiers)
    sub.add_parser("roles", help="show roles").set_defaults(func=cmd_roles)
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    args_in = list(sys.argv[1:] if argv is None else argv)
    if not args_in or (args_in[0].startswith("-") and args_in[0] not in ("-h", "--help")):
        args_in.insert(0, "design")

    parser = build_parser()
    args = parser.parse_args(args_in)
    if not getattr(args, "func", None):
        parser.print_help()
        return 0

    try:
        cfg = Config()
        return args.func(args, cfg)
    except ModelError as err:
        print("Error: %s" % err, file=sys.stderr)
        return 2
    except (EOFError, KeyboardInterrupt):
        print("\nStopped (input ended). To skip the questions, pass --tier and --role.", file=sys.stderr)
        return 130
    except (OSError, ValueError) as err:
        print("Error: %s" % err, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
