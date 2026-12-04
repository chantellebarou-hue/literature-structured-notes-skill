---
case_id: "example-synthetic-thermo-001"
result_sha256: "582ad53446bc3ef8f82663f8cc1412df786d9f24456822cc5c55e07b3edde57a"
title: "Low-Pressure Thermal Conductivity of Silica-Cellulose Hybrid Aerogels (SYNTHETIC ILLUSTRATIVE EXAMPLE)"
status: "completed"
verification_status: "verified"
year: "2025"
venue: "Illustrative Open Notes Preprint"
anchor_valid_rate: 1.0
quote_verified_rate: 1.0
---

# Low-Pressure Thermal Conductivity of Silica-Cellulose Hybrid Aerogels (SYNTHETIC ILLUSTRATIVE EXAMPLE)

> **Case ID:** `example-synthetic-thermo-001` | **Status:** `completed` | **Verification:** `verified` | **Authors:** Lin Chen; Alex Rivera | **Year / Venue:** 2025 / Illustrative Open Notes Preprint

## 1. Executive Summary

本示例研究检验在二氧化硅气凝胶中引入纳米纤维素交联能否在常压干燥（APD）下兼顾低导热与高抗压强度。在 298 K、0.10 atm 干燥氮气（RH < 5%）条件下，15 wt% 配方（SC-15）将有效热导率降至 14.2 ± 0.6 mW/(m·K)（较纯二氧化硅对照组下降 24.5%，p < 0.001），同时抗压模量提升 4.4 倍至 185 ± 11 kPa；但该增益不适用于潮湿常压空气环境且在 450 K 以上因纤维素热解失效。

## 2. Structured Paper Card (Comparable Fields)

| Dimension | Structured Content | Primary Anchor | Verification Mode |
|---|---|---|---|
| **Research Question & Hypotheses** | 检验 15 wt% 纳米纤维素交联能否在常压干燥（ambient-pressure drying, APD）中抑制孔隙坍塌，在降低有效热导率（ETC）的同时维持抗压强度而不形成固相导热通路。 | `[minimal_paper_excerpt] p.1 §S1 ¶6` | `machine_verified` |
| **Data & Materials** | 共制备 42 个样本，其中 2 个预实验样本开裂被排除，Table 1 实测 n = 40 个气凝胶块体（0/5/15/25 wt% 四组，每组 10 个）。 | `[minimal_paper_excerpt] p.1 §S2 ¶8; [minimal_paper_excerpt] p.1 §S_Abstract ¶4; [minimal_paper_excerpt] p.1 §S3 ¶11 (Ta…` | `machine_verified` |
| **Method & Preconditions** | 乙醇中 323 K 陈化 24 h，353 K 常压干燥 12 h；防护热板法在 298 K、0.10 atm、干燥氮气（RH < 5%）测 k_eff；抗压模量应变率 1.0 mm/min。 | `[minimal_paper_excerpt] p.1 §S2 ¶8; [minimal_paper_excerpt] p.1 §S2 ¶9` | `machine_verified` |
| **Key Findings (Condition-Bound)** | SC-15（15 wt%）在 298 K、0.10 atm 干燥氮气下达到最低 k_eff = 14.2 ± 0.6 mW/(m·K)（较 SC-0 降 24.5%，p < 0.001）且模量升至 185 ± 11 kPa（4.4 倍）；增至 25 wt% 时因固相导热桥形成而回升至 17.9 ± 0.8 mW/(m·K)。 | `[minimal_paper_excerpt] p.1 §S3 ¶12; [minimal_paper_excerpt] p.1 §S_Abstract ¶4` | `machine_verified` |
| **Core Conclusions** | 在 450 K 以下、干燥低压环境中，15 wt% 二氧化硅-纤维素交联能够化解力学强度与隔热性能之间的权衡。 | `[minimal_paper_excerpt] p.1 §S4 ¶14` | `source_grounded_interpretive` |
| **Limitations & Validity Boundaries** | （1）所有热导率测试严格限于 0.10 atm 干燥氮气（RH < 5%），潮湿常压空气性能未测；（2）450 K 以上纤维素热解导致快速失重，限制工作温度上限。 | `[minimal_paper_excerpt] p.1 §S4 ¶14` | `machine_verified` |

## 3. Section-Aligned Notes (Original Paper Skeleton)

### S_Abstract Abstract (p.1-1)

- **Logical Role / Purpose:** 概述研究目标、核心量化结果（SC-15 降 24.5%）及主要工作边界（RH < 5%，< 450 K）。
- **Core Summary:** 提出纳米纤维素交联降低气凝胶有效热导率并保持强度的研究问题，报告 SC-15 达到 14.2 ± 0.6 mW/(m·K)（p < 0.001），并明确指出在干燥氮气及 450 K 以下成立。
- **Methods / Conditions:**
  - 298 K
  - 0.10 atm
  - dry nitrogen (RH < 5%)
- **Key Points:**
  - 摘要提及 42 个制备样本，最优配方 SC-15 的 ETC 为 14.2 ± 0.6 mW/(m·K)（对比纯硅对照组 18.8 ± 0.9 mW/(m·K)）。
  - 超过 450 K 时因纤维素热解迅速退化。
- **Transition / Link to Next Section:** 引出引言中纯二氧化硅气凝胶脆性痛点及 15 wt% 交联抑制孔隙坍塌的核心假设。
- **Anchors:** `[minimal_paper_excerpt] p.1 §S_Abstract ¶4`
- **Verbatim Quote:** "the optimal hybrid composition (SC-15) achieves an ETC of 14.2 ± 0.6 mW/(m·K), representing a 24.5% reduction compared with pure silica aerogel controls (18.8 ± 0.9 mW/(m·K), p < 0.001)."

### S1 1. Introduction (p.1-1)

- **Logical Role / Purpose:** 界定研究缺口并提出 15 wt% 交联在常压干燥下抑制坍塌的机制假设。
- **Core Summary:** 说明纯二氧化硅气凝胶易碎而传统复合策略会增加固相导热，进而提出 15 wt% 纳米纤维素交联的验证假设。
- **Methods / Conditions:**
  - ambient-pressure drying (APD)
  - 15 wt% nanocellulose crosslinking
- **Key Points:**
  - 既有复合方案常因固相导热增加抵消隔热收益。
  - 假设 15 wt% 纳米纤维素可抑制 APD 孔隙坍塌且不形成渗流导热通路。
- **Transition / Link to Next Section:** 过渡至第 2 节的样本制备、干燥工艺与测试表征条件。
- **Anchors:** `[minimal_paper_excerpt] p.1 §S1 ¶6`
- **Verbatim Quote:** "Silica aerogels exhibit low thermal conductivity but suffer from severe brittleness during handling."

### S2 2. Materials and Experimental Conditions (p.1-1)

- **Logical Role / Purpose:** 给出样本量、排除规则、工艺参数与测试前提条件，并披露未报告项。
- **Core Summary:** 说明排除 2 个开裂预实验样本后实测 n = 40 个块体，详细规定陈化、常压干燥、热导率及抗压测试条件，同时说明未报告随机化与单样本原始数据。
- **Methods / Conditions:**
  - 24 h aging at 323 K in ethanol
  - APD at 353 K for 12 h
  - guarded hot-plate at 298 K, 0.10 atm, dry N2 (RH < 5%)
  - strain rate 1.0 mm/min
- **Key Points:**
  - 4 个纤维素添加梯度：0、5、15、25 wt%，实测共 n = 40。
  - 未报告批次随机化流程及单个样本重复值。
- **Transition / Link to Next Section:** 为第 3 节 Table 1 的梯度消融数据提供实验条件基准。
- **Anchors:** `[minimal_paper_excerpt] p.1 §S2 ¶9`
- **Verbatim Quote:** "Sample batch randomization procedures and raw individual sample replicates were not described in this short synthetic note."

### S3 3. Results and Ablation (p.1-1)

- **Logical Role / Purpose:** 通过 Table 1 对比不同纤维素配比，验证最优配比与过量失效机理。
- **Core Summary:** 展示 0/5/15/25 wt% 四组热导率与抗压模量：SC-15 达到最低热导率 14.2 ± 0.6 mW/(m·K) 与 185 ± 11 kPa 模量；SC-25 因纤维连续导热桥导致热导率回升至 17.9 ± 0.8 mW/(m·K)。
- **Methods / Conditions:**
  - n = 40 total (10 per group)
  - 298 K, 0.10 atm, dry N2
- **Key Points:**
  - SC-0 到 SC-15：k_eff 由 18.8 ± 0.9 降至 14.2 ± 0.6 mW/(m·K)，模量由 42 ± 5 升至 185 ± 11 kPa。
  - SC-25：模量继续升至 212 ± 14 kPa，但 k_eff 反弹至 17.9 ± 0.8 mW/(m·K)。
- **Transition / Link to Next Section:** 引出第 4 节对湿度、气压与温度边界条件及总体结论的界定。
- **Anchors:** `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1); [minimal_paper_excerpt] p.1 §S3 ¶12`
- **Verbatim Quote:** "Table 1: Measured effective thermal conductivity (k_eff) and compressive modulus across cellulose loadings at 298 K, 0.10 atm, dry N2 (n = 40 total; 10 per group)."

### S4 4. Limitations and Conclusions (p.1-1)

- **Logical Role / Purpose:** 明确给出两条适用边界条件并总结结论。
- **Core Summary:** 限定结论仅在 450 K 以下干燥低压环境中成立，指出常压潮湿空气表现未经测试且高温热解构成上限。
- **Methods / Conditions:**
  - Operating temperature < 450 K
  - Dry low-pressure atmosphere (0.10 atm, RH < 5%)
- **Key Points:**
  - 潮湿常压空气性能未测试。
  - 热重分析显示 450 K 以上纤维素分解导致快速失重。
- **Transition / Link to Next Section:** terminal_section
- **Anchors:** `[minimal_paper_excerpt] p.1 §S4 ¶14`
- **Verbatim Quote:** "thermogravimetric analysis shows rapid mass loss above 450 K due to cellulose decomposition, limiting operating temperature."

## 4. Condition-Bound Key Findings & Evidence Ledger

| ID | Finding / Claim | Quantitative Evidence | Preconditions & Scope | Source Anchor | Verification |
|---|---|---|---|---|---|
| `F1` | 15 wt% 纳米纤维素交联（SC-15）同时显著降低有效热导率并大幅提升抗压模量。 | k_eff = 14.2 ± 0.6 vs 18.8 ± 0.9 mW/(m·K) (-24.5%, p < 0.001); compressive modulus = 185 ± 11 vs 42 ± 5 kPa (4.4-fold, n = 10 per group) | Measured under dry nitrogen (RH < 5%) at 298 K and 0.10 atm; Aged 24 h at 323 K in ethanol and ambient-pressure dried 12 h at 353 K; Compressive modulus measured at 1.0 mm/min strain rate | `[minimal_paper_excerpt] p.1 §S_Abstract ¶4; [minimal_paper_excerpt] p.1 §S3 ¶12` | `machine_verified` |
| `F2` | 过量添加纤维素至 25 wt%（SC-25）会形成连续固相导热桥，使热导率较 SC-15 反弹升高。 | k_eff rises from 14.2 ± 0.6 to 17.9 ± 0.8 mW/(m·K) while compressive modulus increases to 212 ± 14 kPa | 25 wt% cellulose loading (SC-25); 298 K, 0.10 atm, dry nitrogen (RH < 5%) | `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1); [minimal_paper_excerpt] p.1 §S3 ¶12` | `machine_verified` |

## 5. Canonicalized Knowledge Points & Terminology

| ID | Canonical Term / Concept | Aliases / Symbols | Category | Definition / Role | Anchor |
|---|---|---|---|---|---|
| `KP1` | **Effective Thermal Conductivity** | ETC; k_eff | `variable` | 气凝胶在给定温度与气压下的表观综合热导率，由防护热板装置测得。 | `[minimal_paper_excerpt] p.1 §S2 ¶9` |
| `KP2` | **Ambient-Pressure Drying** | APD | `method` | 气凝胶常压干燥工艺（本文中为 353 K 干燥 12 h，干燥前在乙醇中 323 K 陈化 24 h）。 | `[minimal_paper_excerpt] p.1 §S2 ¶8` |

## 6. Boundaries, Unreported Items, Conflicts & Uncertainty

### Unreported Items (`not_reported`)
- **Sample batch randomization procedures and raw individual sample replicates** (`not_reported`) — *Searched:* `randomization, raw individual sample replicates, supplementary` — *Impact:* Prevents independent re-computation of p < 0.001 and variance homogeneity checks.
- **Ambient humid-air thermal conductivity (1 atm, typical RH)** (`not_reported`) — *Searched:* `humid-air, 1 atm, ambient` — *Impact:* Results cannot be extrapolated to standard building/ambient-air insulation without further testing.

### Material / Internal Conflicts (`conflicting`)
- **C1** (`explained_by_scope_difference`): Abstract states 'Across 42 fabricated samples tested at 298 K and 0.10 atm', whereas Section 2 and Table 1 clarify that 2 pilot samples cracked before measurement and only n = 40 monoliths were measured.
  - Abstract implies 42 fabricated samples were tested at 298 K and 0.10 atm. (`[minimal_paper_excerpt] p.1 §S_Abstract ¶4`)
  - Section 2 & Table 1 report 2 cracked pilot samples excluded before measurement, leaving n = 40 measured monoliths. (`[minimal_paper_excerpt] p.1 §S2 ¶8`)

### Uncertainty & Human-Review Flags (`cannot_determine` / `needs_human_review`)
- **Statistical test specification for p < 0.001** (`severity=low`): Abstract reports p < 0.001 without naming the statistical test (e.g., two-sample t-test vs. ANOVA/Tukey) or providing raw replicates. — *Anchors:* `[minimal_paper_excerpt] p.1 §S_Abstract ¶4` — *Human Action:* Verify statistical test methodology if reusing quantitative significance in a meta-analysis.

## 7. Automated Verification Summary

- **Bound Result SHA-256:** `582ad53446bc3ef8f82663f8cc1412df786d9f24456822cc5c55e07b3edde57a`
- **Verifier Passed:** `True`
- **Contract OK / Semantic Audit OK:** `True` / `True`
- **Valid Anchors:** `1.0` (30 total)
- **Quote Text Hits (literal text match only):** `1.0` (24 total)
- **Numeric Grounding Rate:** `1.0` (75 checked)
- **Section Coverage / Order Fidelity:** `1.0` / `1.0`
