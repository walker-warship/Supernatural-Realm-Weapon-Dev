# TSR Weapon Designer

WALKER.WARSHIP

A tool for the Supernatural Realm (TSR) development team. Pick a **tier** and a **role**, and it works out the damage numbers for a weapon so that its Power Score lands in the tier's band. It follows the "If you read nothing else" recipe from the Combat and Weapons Rebalancing Proposal I sent in. 

TLDR; weapon damage and stat calculator based on the tier weapon you want to make.

No installs needed. You only need Python 3.8 or newer (https://www.python.org/downloads/).

## Quick start

Open a terminal in this folder and run:

    python weapon_designer.py          (Mac/Linux: python3 weapon_designer.py)
                                       (Windows:    py weapon_designer.py)

The program asks, in order:

1. Weapon name
2. **Tier** (Starter, Common, Rare, Epic, Legendary, Soulbound)
3. **Role** (Balanced, Speed, Precision, Heavy, Reach, Impact, and so on)
4. **Effects.** The effect score (Utility) is shown first, because it is subtracted from the damage budget before damage is solved.
5. The role's numbers (swing gap, recovery, hit window, hitbox). Press Enter to keep the defaults.
6. Where in the band to aim (middle is recommended)

# Note that this means the effect must be decided beforehand. If none, it's 0. ^^^

You get a **design sheet** with the solved M1, finisher and Critical damage, the step-by-step working, a guardrail check, and where the weapon sits against the current roster. At the end it offers to save the sheet into `designs/`.

## What the effect score is

Effects cost damage. **Each Utility point removes about 0.42 DPS.**

| Effect | Utility |
|---|---|
| Guardbreaking Critical | +6 |
| Unparryable Critical | +4 |
| Bleed | +0.25 per 1% bleed |

Guardbreak and unparryable cannot be on the same weapon (guardrail 3). Run `python weapon_designer.py effects` to see the table any time.

## Other commands

    python weapon_designer.py design --tier epic --role precision --name "Moonlit Stiletto" --bleed 8
    python weapon_designer.py evaluate examples/example_weapon.json   (score a weapon you already have)
    python weapon_designer.py roster                                  (proposed roster scores)
    python weapon_designer.py roster --current                        (today's live weapons)
    python weapon_designer.py effects | tiers | roles
    python weapon_designer.py design --help                           (every option)

Useful `design` options: `--target mid|low|high|<number>`, `--guardbreak`, `--unparryable`, `--bleed N`, `--no-effects`, `--crit-gain 0.06`, `--json`, and `--save PATH`. `evaluate` exits with an error code if a guardrail fails, so it can be used in checks.

## Changing the numbers (no programming needed)

Everything the team might tune is in `weapon_balance/data/`. Edit the files in any text editor, keeping the quotes and commas as they are.

- `constants.json`: Sword baseline DPS (41.9), weights, the 0.88 Tier 7 speed-up, Critical cooldown, guardrail limits.
- `tiers.json`: the score bands and aim points.
- `archetypes.json`: the starting numbers for each role.
- `effects.json`: the effect score table.
- `roster_proposed.json` / `roster_current.json`: the weapons used for the roster comparison.

**Adding an effect:** copy an existing block in `effects.json`, give it a new id, name and point value, and set `"agreed": false`. Until the team agrees a value and you change it to `true`, the design sheet flags it and guardrail 5 fails (a new effect needs an agreed Utility value before the weapon ships).

**Adding a weapon to the roster:** copy a weapon block in `roster_proposed.json` and fill in its numbers.

## Run the tests

    python -m unittest discover -s tests

## Things to know

- **Not playtested.** "Balanced" here means consistent with the Power Score model. Step 8 of the recipe, playtesting, still applies.
- Numbers assume 400 stat points and Tier 7.
- The Critical gain defaults to 6%, as in the recipe. The proposal's table solved some weapons at 5% to 9%, so results can differ slightly from it for those weapons. Use `--crit-gain` to match.
- The Nightglass Scythe and Packmaster's Cleave are Soulbound, but their proposed numbers were solved for Legendary (about 132), so the roster flags them as below the Soulbound band (140-148). Re-solve them with `design --tier soulbound --role reach` (or `impact`).
- The Mage Staff in the roster assumes scaling with 80% Mana.

How the maths works: see `docs/HOW_IT_WORKS.md`.

Thank you all :]
