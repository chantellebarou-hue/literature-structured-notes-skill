---
case_id: "<CASE_ID>"
title: "<PAPER_TITLE>"
status: "completed"
year: "<YEAR>"
venue: "<VENUE>"
anchor_valid_rate: 1.0
quote_verified_rate: 1.0
---

# <PAPER_TITLE>

> **Case ID:** `<CASE_ID>` | **Status:** `<STATUS>` | **Authors:** <AUTHORS> | **Year / Venue:** <YEAR> / <VENUE>

## 1. Executive Summary

<3–5 grounded sentences capturing research question, core method, key condition-bound finding, and main limitation.>

## 2. Structured Paper Card (Comparable Fields)

| Dimension | Structured Content | Primary Anchor | Verification Mode |
|---|---|---|---|
| **Research Question & Hypotheses** | <...> | `[doc] p.1 §S1 ¶4` | `machine_verified` |
| **Data & Materials** | <...> | `[doc] p.2 §S2.1 ¶12` | `machine_verified` |
| **Method & Preconditions** | <...> | `[doc] p.3 §S2.2 ¶18` | `machine_verified` |
| **Key Findings (Condition-Bound)** | <...> | `[doc] p.5 §S3.1 ¶34` | `machine_verified` |
| **Core Conclusions** | <...> | `[doc] p.7 §S5 ¶55` | `source_grounded_interpretive` |
| **Limitations & Validity Boundaries** | <...> | `[doc] p.6 §S4.2 ¶49` | `machine_verified` |

## 3. Section-Aligned Notes (Original Paper Skeleton)

### S1 <Original Section 1 Heading> (p.1-2)
- **Logical Role / Purpose:** <...>
- **Core Summary:** <...>
- **Methods / Conditions:** <...>
- **Key Points:**
  - <...>
- **Transition / Link to Next Section:** <...>
- **Anchors:** `[doc] p.1 §S1 ¶4`
- **Verbatim Quote:** "<Original-language exact quote>"

## 4. Condition-Bound Key Findings & Evidence Ledger

| ID | Finding / Claim | Quantitative Evidence | Preconditions & Scope | Source Anchor | Verification |
|---|---|---|---|---|---|
| `F1` | <...> | <Exact number + unit + CI/p-value> | <Dataset, N, regime, assumptions> | `[doc] p.5 §S3.1 ¶34 (Tab.1)` | `machine_verified` |

## 5. Canonicalized Knowledge Points & Terminology

| ID | Canonical Term / Concept | Aliases / Symbols | Category | Definition / Role | Anchor |
|---|---|---|---|---|---|
| `KP1` | **<Canonical Name>** | `<ABBR / alias>` | `method` | <...> | `[doc] p.3 §S2.2 ¶19` |

## 6. Boundaries, Unreported Items, Conflicts & Uncertainty

### Unreported Items (`not_reported`)
- `<Item>`: Searched `<probes>` across full document; not reported. Impact: `<...>`.

### Material / Internal Conflicts (`conflicting`)
- `<Conflict description>`: Position A (`[doc] p.1 §S1 ¶2`) vs. Position B (`[doc] p.5 §S3.1 ¶36`). Resolution: `unresolved_needs_human_review`.

### Uncertainty & Human-Review Flags
- `<Topic>`: `<Reason>` -> Human action: `<...>`.

## 7. Automated Verification Summary

- Generated deterministically from `/app/work/verification_report.json`.
