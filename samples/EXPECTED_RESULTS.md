# Synthetic sample estimates: expected results

`sample_contractor_estimate.pdf` and `sample_adjuster_estimate.pdf` are **synthetic**.
Every company, person, address, claim number and price is invented for testing.
Regenerate them with `python backend/scripts/generate_samples.py`.

The expected values below were worked out by hand from the sample data. They are
checked automatically by `backend/tests/test_samples_acceptance.py`.

## Documents

| | Line items | Line item total | Stated total check |
|---|---:|---:|---|
| Contractor estimate | 16 (2 pages) | $7,190.90 | matches |
| Adjuster estimate | 14 (2 pages) | $5,398.10 | matches |
| **Net difference** | | **+$1,792.80** | |

## Contractor estimate higher (ranked, gap = contractor − adjuster)

| Rank | Contractor line | Adjuster line | Scenario | Gap |
|---:|---|---|---|---:|
| 1 | 6 Detach & reset base cabinets | none | Omitted item | +$399.00 |
| 2 | 15 Contents - move out then reset | none | Omitted item | +$225.00 |
| 3 | 2 Dehumidifier | 2 | Quantity 6 vs 4 EA | +$170.00 |
| 4 | 16 Haul debris | 14 | Quantity 2 vs 1 EA; adjuster unit price **not listed** (`--`), so totals are compared | +$150.00 |
| 5 | 12 Carpet - mid grade | 10 | Quantity 462 vs 420 SF | +$130.20 |
| 6 | 4 Apply antimicrobial agent | none | Omitted item | +$126.00 |
| 7 | 5 Drywall 1/2" | 4 (different wording, same code) | Quantity +40 SF (+$90.00) and price +$0.15/SF (+$24.00) | +$114.00 |
| 8 | 3 Air mover | 3 | Unit price $32 vs $28 | +$72.00 |
| 9 | 9 Vinyl floor covering | 7 | **Unit conversion**: 18 SY vs 160 SF (17.78 SY); $45.00/SY vs $42.75/SY | +$50.00 |
| | | | **Total** | **+$1,436.20** |

## Adjuster estimate higher (shown separately)

| Contractor line | Adjuster line | Scenario | Gap |
|---|---|---|---:|
| none | 6 Mask and prep for paint | Item only in adjuster estimate | −$88.00 |
| 13 Baseboard | 11 | Unit price $4.75 vs $4.95 | −$8.40 |
| | | **Total** | **−$96.40** |

## Needs review (not in any gap total)

| Contractor line | Candidate adjuster line(s) | Why | Unconfirmed difference |
|---|---|---|---:|
| 10 Laminate countertop (12 LF) | 8 Countertop - laminate (25 SF) | **Incompatible units** (LF vs SF): quantities and prices are not compared | +$54.00 |
| 14 Paint trim (64 LF) | 12 Paint baseboard (42 LF) and 13 Paint door/window trim (22 LF) | **Ambiguous match**: two similar candidates, so Resync does not guess | $0.00 |

## Possible duplicate (excluded)

Contractor line 7 is identical to line 6 (Detach & reset base cabinets, $399.00). It is listed
once as a duplicate and not counted, so the cabinets gap is not counted twice.

## Matched with no difference

Contractor 1 ↔ adjuster 1 (water extraction), contractor 8 ↔ adjuster 5 (paint walls, matched by
description only because the adjuster line has no code), contractor 11 ↔ adjuster 9 (carpet pad).

## Reconciliation

confirmed gaps (+1,436.20 − 96.40) + review difference (593.60 − 539.60) + excluded duplicate (399.00)
= 1,339.80 + 54.00 + 399.00 = **1,792.80** = net difference.

## Demo supplement

Selecting all 9 confirmed contractor-higher items plus the countertop (marked reviewed, $54.00)
produces a supplement draft totaling **$1,490.20**. The ambiguous trim item, the duplicate and the
adjuster-higher rows are not included.
