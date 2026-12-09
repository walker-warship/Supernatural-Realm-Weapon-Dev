# How the Weapon Designer works

Everything is measured against the **Sword**, which scores 100 (Sword DPS with Critical = 41.9).

## Power Score

    Power Score = Damage score + Reach + Startup + Utility

- **Damage score** = 100 x (best sustained DPS with Critical) / 41.9
- **Reach** = 0.25 x (average of M1 range / 6.8 and M1 width / 8.0, as a percentage, minus 100). Sword box is 6.8 x 8.0.
- **Startup** = -0.15 x (% slower than the Sword's 0.24 s hit window start). Faster than the Sword gives a bonus.
- **Utility** = effects: guardbreak Critical +6, unparryable Critical +4, bleed +0.25 per 1%.

## The 8 steps the tool follows

1. Pick the tier and aim for the middle of its band (94, 101, 109, 118.5, 132, 144).
2. Pick the role; this sets swing gap, recovery, hit window, hitbox and effects.
3. Work out Reach, Startup and Utility. Subtract them from the target score. What remains is the **Damage score**.
4. DPS with Crit = Damage score x 0.419.
5. With a 6% Critical gain, M1 DPS = DPS with Crit / 1.06.
6. String damage = M1 DPS x (3 x swing gap + recovery) x 0.88. Split it into 3 M1s and a finisher. (0.88 is the Tier 7 12% speed-up.)
7. Critical damage = M1 DPS x (Critical lock time + 0.48). The 0.48 is the 8 s cooldown x 6%.
8. Check the guardrails, then playtest.

## Guardrails

1. M1 box no larger than 11 x 12.
2. Hit window start no later than 0.45 s.
3. Only one of guardbreak or unparryable.
4. Score inside the chosen tier band.
5. A new effect needs an agreed Utility value before the weapon ships.

## Why effects cost damage

Each Utility point is worth about 0.419 DPS, so a +6 guardbreak Critical takes roughly 2.5 DPS out of the weapon.
