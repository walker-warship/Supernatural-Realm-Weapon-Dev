"""Run with:  python -m unittest discover -s tests -v"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from weapon_balance.model import (  # noqa: E402
    Config,
    ModelError,
    PRESET_KEYS,
    Weapon,
    check_guardrails,
    design,
    evaluate,
    load_roster,
    resolve_target,
)

CFG = Config()

# Power Scores printed in the Combat Rebalance Proposal.
PROPOSAL_CURRENT = {
    "Fists": 100.3,
    "Sword": 102.3,
    "Mage Staff": 90.7,
    "Dagger": 110.1,
    "Dual Daggers": 101.3,
    "Minuit Needle": 108.9,
    "Zweihander": 89.6,
    "Nightglass Scythe": 134.2,
    "Packmaster's Cleave": 141.1,
}
PROPOSAL_PROPOSED = {
    "Fists": 94.0,
    "Sword": 100.9,
    "Mage Staff": 101.1,
    "Dagger": 101.2,
    "Dual Daggers": 109.2,
    "Minuit Needle": 118.7,
    "Zweihander": 118.6,
    "Nightglass Scythe": 132.0,
    "Packmaster's Cleave": 132.1,
}


class ReproducesTheProposal(unittest.TestCase):
    def test_current_roster_scores(self):
        for w, ev in load_roster(CFG, "current"):
            self.assertAlmostEqual(ev.total, PROPOSAL_CURRENT[w.name], delta=0.11, msg=w.name)

    def test_proposed_roster_scores(self):
        for w, ev in load_roster(CFG, "proposed"):
            self.assertAlmostEqual(ev.total, PROPOSAL_PROPOSED[w.name], delta=0.11, msg=w.name)

    def test_current_dps_matches_game_data(self):
        # DPS with Crit published from the game's own combat modules.
        published = {"Fists": 41.5, "Sword": 41.5, "Dagger": 45.3, "Packmaster's Cleave": 53.8}
        for w, ev in load_roster(CFG, "current"):
            if w.name in published:
                self.assertAlmostEqual(ev.crit_dps, published[w.name], delta=0.15, msg=w.name)

    def test_sword_is_the_yardstick(self):
        sword = Weapon.from_dict(
            {
                "name": "Sword", "m1": 23.3, "finisher": 22.9, "critical": 32.4,
                "swing_gap": 0.50, "recovery": 1.01, "hit_window_start": 0.24, "crit_lock": 0.85,
                "m1_range": 6.8, "m1_width": 8.0,
            }
        )
        ev = evaluate(CFG, sword)
        self.assertAlmostEqual(ev.reach, 0.0, places=6)
        self.assertAlmostEqual(ev.startup, 0.0, places=6)
        self.assertAlmostEqual(ev.damage_score, 100.0, delta=0.5)


class DesignRoundTrips(unittest.TestCase):
    def test_every_tier_and_role_lands_on_target(self):
        for tier in CFG.tiers:
            for arch in CFG.archetypes:
                with self.subTest(tier=tier.id, role=arch.id):
                    res = design(CFG, name="t", tier=tier, target=tier.target, preset=arch.preset)
                    self.assertAlmostEqual(res.evaluation.total, tier.target, delta=0.4)
                    self.assertTrue(tier.low <= res.evaluation.total <= tier.high)

    def test_dps_with_crit_follows_the_image_formula(self):
        tier = CFG.tier("epic")
        arch = CFG.archetype("precision")
        res = design(CFG, name="t", tier=tier, target=118.5, preset=arch.preset, effects={"bleed": 8})
        c = res.calc
        self.assertAlmostEqual(c["dps_with_crit"], c["damage_score"] * 0.419, places=6)
        self.assertAlmostEqual(c["m1_dps"], c["dps_with_crit"] / 1.06, places=6)
        self.assertAlmostEqual(c["critical_raw"], c["m1_dps"] * (arch.preset["crit_lock"] + 0.48), places=6)
        self.assertAlmostEqual(c["string_damage"], c["m1_dps"] * (3 * arch.preset["swing_gap"] + arch.preset["recovery"]) * 0.88, places=6)

    def test_critical_gain_is_what_the_model_promises(self):
        res = design(CFG, name="t", tier="rare", target=109, preset=CFG.archetype("combo").preset)
        ev = res.evaluation
        self.assertAlmostEqual(ev.crit_dps / ev.m1_dps, 1.06, delta=0.01)

    def test_effects_reduce_the_damage_budget(self):
        preset = CFG.archetype("balanced").preset
        plain = design(CFG, name="a", tier="common", target=101, preset=preset)
        bleedy = design(CFG, name="b", tier="common", target=101, preset=preset, effects={"bleed": 8})
        self.assertAlmostEqual(plain.calc["damage_score"] - bleedy.calc["damage_score"], 2.0, places=6)
        self.assertLess(bleedy.weapon.m1, plain.weapon.m1)

    def test_designed_weapon_matches_proposed_sword(self):
        # The proposal's Sword was solved with a 5% Critical gain; the 8-step recipe uses 6%.
        res = design(
            CFG, name="Sword", tier="common", target=100.9, preset=CFG.archetype("balanced").preset,
            effects={"bleed": 8}, crit_gain=0.05,
        )
        self.assertAlmostEqual(res.weapon.m1, 21.9, delta=0.15)
        self.assertAlmostEqual(res.weapon.critical, 49.3, delta=0.6)

    def test_default_gain_is_six_percent(self):
        res = design(
            CFG, name="Sword", tier="common", target=100.9, preset=CFG.archetype("balanced").preset,
            effects={"bleed": 8},
        )
        self.assertEqual(res.crit_gain, 0.06)
        self.assertLess(res.weapon.m1, 21.9)  # a bigger Critical gain leaves less for M1s


class Guardrails(unittest.TestCase):
    def _res(self, **kw):
        base = dict(name="t", tier="legendary", target=132, preset=CFG.archetype("reach").preset)
        base.update(kw)
        return design(CFG, **base)

    def test_clean_design_passes(self):
        self.assertTrue(self._res(effects={"unparryable_crit": 1}).shippable)

    def test_guardbreak_and_unparryable_together_fail(self):
        res = self._res(effects={"guardbreak_crit": 1, "unparryable_crit": 1})
        self.assertFalse(res.shippable)
        self.assertFalse(next(c for c in res.checks if c.id == 3).passed)

    def test_oversized_box_fails(self):
        preset = dict(CFG.archetype("reach").preset, m1_range=11.5)
        res = self._res(preset=preset)
        self.assertFalse(next(c for c in res.checks if c.id == 1).passed)

    def test_slow_hit_window_fails(self):
        preset = dict(CFG.archetype("impact").preset, hit_window_start=0.50)
        res = self._res(preset=preset)
        self.assertFalse(next(c for c in res.checks if c.id == 2).passed)

    def test_draft_effect_blocks_shipping(self):
        res = self._res(draft_effects=[("Knockback", 2.0)])
        self.assertFalse(res.shippable)
        self.assertFalse(next(c for c in res.checks if c.id == 5).passed)

    def test_band_check_catches_out_of_band_weapon(self):
        roster = {w.name: (w, ev) for w, ev in load_roster(CFG, "proposed")}
        w, ev = roster["Packmaster's Cleave"]  # Soulbound, but solved for Legendary
        band = next(c for c in check_guardrails(CFG, w, ev) if c.id == 4)
        self.assertFalse(band.passed)


class BadInput(unittest.TestCase):
    def test_unknown_tier(self):
        with self.assertRaises(ModelError):
            CFG.tier("mythic")

    def test_target_outside_band(self):
        with self.assertRaises(ModelError):
            resolve_target(CFG.tier("epic"), 130)

    def test_target_names(self):
        epic = CFG.tier("epic")
        self.assertEqual(resolve_target(epic, None), 118.5)
        self.assertEqual(resolve_target(epic, "low"), 116.0)
        self.assertEqual(resolve_target(epic, "high"), 121.0)

    def test_missing_role_numbers(self):
        with self.assertRaises(ModelError):
            design(CFG, name="t", tier="epic", target=118.5, preset={"swing_gap": 0.5})

    def test_unknown_effect(self):
        with self.assertRaises(ModelError):
            design(CFG, name="t", tier="epic", target=118.5, preset=CFG.archetype("heavy").preset, effects={"nope": 1})

    def test_weapon_file_missing_field(self):
        with self.assertRaises(ModelError):
            Weapon.from_dict({"name": "x"})

    def test_all_preset_keys_present_in_every_role(self):
        for a in CFG.archetypes:
            for key in PRESET_KEYS:
                self.assertIn(key, a.preset)


if __name__ == "__main__":
    unittest.main()
