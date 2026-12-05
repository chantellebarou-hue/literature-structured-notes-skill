---
case_id: "example-synthetic-thermo-001"
result_sha256: "2f5aaed2a94bfc98312639f7d96b1a01dfb73909b7348030880156dd20877948"
title: "Low-Pressure Thermal Conductivity of Silica-Cellulose Hybrid Aerogels (SYNTHETIC ILLUSTRATIVE EXAMPLE)"
status: "completed"
verification_status: "verified"
year: "2025"
venue: "Illustrative Open Notes Preprint"
anchor_valid_rate: 1.0
quote_verified_rate: 1.0
---

# Low-Pressure Thermal Conductivity of Silica-Cellulose Hybrid Aerogels (SYNTHETIC ILLUSTRATIVE EXAMPLE)

> **Case ID:** `example-synthetic-thermo-001` | **Status:** `completed` | **Verification:** `verified` | **作者:** Lin Chen; Alex Rivera | **年份 / 出处:** 2025 / Illustrative Open Notes Preprint

> **状态说明:** Synthetic illustrative mini-paper fully parsed, section-aligned, and verified against doc_index.json; one sample-count discrepancy between Abstract (42 fabricated) and Section 2/Table 1 (40 measured) is explicitly documented in conflicts.

## 1. 核心摘要（Executive Summary）

本示例研究检验在二氧化硅气凝胶中引入纳米纤维素交联能否在常压干燥（APD）下兼顾低导热与高抗压强度。在 298 K、0.10 atm 干燥氮气（RH < 5%）条件下，15 wt% 配方（SC-15）将有效热导率降至 14.2 ± 0.6 mW/(m·K)（较纯二氧化硅对照组下降 24.5%，p < 0.001），同时抗压模量提升 4.4 倍至 185 ± 11 kPa；但该增益不适用于潮湿常压空气环境且在 450 K 以上因纤维素热解失效。

## 2. 结构化论文卡片（Structured Paper Card）

- **研究问题与核心假设** (`machine_verified`): 检验 15 wt% 纳米纤维素交联能否在常压干燥（ambient-pressure drying, APD）中抑制孔隙坍塌，在降低有效热导率（ETC）的同时维持抗压强度而不形成固相导热通路。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S1 ¶6`
  - *原文引文:* "This study tests the hypothesis that 15 wt% nanocellulose crosslinking suppresses pore collapse during ambient-pressure drying (APD) without creating percolating conductive pathways." (`[minimal_paper_excerpt] p.1 §S1 ¶6`)
- **数据与实验材料** (`machine_verified`): 共制备 42 个样本，其中 2 个预实验样本开裂被排除，Table 1 实测 n = 40 个气凝胶块体（0/5/15/25 wt% 四组，每组 10 个）。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S2 ¶8; [minimal_paper_excerpt] p.1 §S_Abstract ¶4; [minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)`
  - *原文引文:* "two early pilot samples cracked before measurement and were excluded from Table 1, leaving n = 40 measured monoliths across four cellulose loadings: 0, 5, 15, and 25 wt%" (`[minimal_paper_excerpt] p.1 §S2 ¶8`)
  - *原文引文:* "Across 42 fabricated samples tested at 298 K and 0.10 atm, the optimal hybrid composition (SC-15) achieves an ETC of 14.2 ± 0.6 mW/(m·K), representing a 24.5% reduction compared with pure silica aerogel controls (18.8 ± 0.9 mW/(m·K), p < 0.001)." (`[minimal_paper_excerpt] p.1 §S_Abstract ¶4`)
- **方法设计与前置条件** (`machine_verified`): 乙醇中 323 K 陈化 24 h，353 K 常压干燥 12 h；防护热板法在 298 K、0.10 atm、干燥氮气（RH < 5%）测 k_eff；抗压模量应变率 1.0 mm/min。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S2 ¶8; [minimal_paper_excerpt] p.1 §S2 ¶9`
  - *原文引文:* "All specimens were aged for 24 h at 323 K in ethanol before ambient-pressure drying (APD) at 353 K for 12 h." (`[minimal_paper_excerpt] p.1 §S2 ¶8`)
  - *原文引文:* "Effective thermal conductivity (ETC, symbol k_eff) was measured with a guarded hot-plate apparatus under dry nitrogen at 298 K and 0.10 atm (relative humidity < 5%)." (`[minimal_paper_excerpt] p.1 §S2 ¶9`)
- **核心发现（条件绑定）** (`machine_verified`): SC-15（15 wt%）在 298 K、0.10 atm 干燥氮气下达到最低 k_eff = 14.2 ± 0.6 mW/(m·K)（较 SC-0 降 24.5%，p < 0.001）且模量升至 185 ± 11 kPa（4.4 倍）；增至 25 wt% 时因固相导热桥形成而回升至 17.9 ± 0.8 mW/(m·K)。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S3 ¶12; [minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1); [minimal_paper_excerpt] p.1 §S_Abstract ¶4`
  - *原文引文:* "At 15 wt% loading (SC-15), k_eff drops to 14.2 ± 0.6 mW/(m·K) while compressive modulus increases 4.4-fold from 42 ± 5 kPa to 185 ± 11 kPa." (`[minimal_paper_excerpt] p.1 §S3 ¶12`)
  - *原文引文:* "Table 1: Measured effective thermal conductivity (k_eff) and compressive modulus across cellulose loadings at 298 K, 0.10 atm, dry N2 (n = 40 total; 10 per group)." (`[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)`)
- **核心结论** (`source_grounded_interpretive`): 在 450 K 以下、干燥低压环境中，15 wt% 二氧化硅-纤维素交联能够化解力学强度与隔热性能之间的权衡。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S4 ¶14`
  - *原文引文:* "Within dry, low-pressure environments below 450 K, 15 wt% silica-cellulose crosslinking resolves the strength-insulation trade-off." (`[minimal_paper_excerpt] p.1 §S4 ¶14`)
- **局限性与适用边界** (`machine_verified`): （1）所有热导率测试严格限于 0.10 atm 干燥氮气（RH < 5%），潮湿常压空气性能未测；（2）450 K 以上纤维素热解导致快速失重，限制工作温度上限。
  - *锚点:* `[minimal_paper_excerpt] p.1 §S4 ¶14`
  - *原文引文:* "all thermal conductivity values were measured strictly under dry nitrogen (RH < 5%) at 0.10 atm, so ambient humid-air performance remains untested" (`[minimal_paper_excerpt] p.1 §S4 ¶14`)

## 3. 原生章节逐节笔记（Section-Aligned Notes）

### S_Abstract Abstract (p.1-1)

- **逻辑定位 / 目的:** 概述研究目标、核心量化结果（SC-15 降 24.5%）及主要工作边界（RH < 5%，< 450 K）。
- **核心内容摘要:** 提出纳米纤维素交联降低气凝胶有效热导率并保持强度的研究问题，报告 SC-15 达到 14.2 ± 0.6 mW/(m·K)（p < 0.001），并明确指出在干燥氮气及 450 K 以下成立。
- **方法与实验条件:**
  - 298 K
  - 0.10 atm
  - dry nitrogen (RH < 5%)
- **核心要点:**
  - 摘要提及 42 个制备样本，最优配方 SC-15 的 ETC 为 14.2 ± 0.6 mW/(m·K)（对比纯硅对照组 18.8 ± 0.9 mW/(m·K)）。
  - 超过 450 K 时因纤维素热解迅速退化。
- **承上启下关系:** 引出引言中纯二氧化硅气凝胶脆性痛点及 15 wt% 交联抑制孔隙坍塌的核心假设。
- **原文锚点:** `[minimal_paper_excerpt] p.1 §S_Abstract ¶4`
- **原文引文** (`[minimal_paper_excerpt] p.1 §S_Abstract ¶4`): "the optimal hybrid composition (SC-15) achieves an ETC of 14.2 ± 0.6 mW/(m·K), representing a 24.5% reduction compared with pure silica aerogel controls (18.8 ± 0.9 mW/(m·K), p < 0.001)."

### S1 1. Introduction (p.1-1)

- **逻辑定位 / 目的:** 界定研究缺口并提出 15 wt% 交联在常压干燥下抑制坍塌的机制假设。
- **核心内容摘要:** 说明纯二氧化硅气凝胶易碎而传统复合策略会增加固相导热，进而提出 15 wt% 纳米纤维素交联的验证假设。
- **方法与实验条件:**
  - ambient-pressure drying (APD)
  - 15 wt% nanocellulose crosslinking
- **核心要点:**
  - 既有复合方案常因固相导热增加抵消隔热收益。
  - 假设 15 wt% 纳米纤维素可抑制 APD 孔隙坍塌且不形成渗流导热通路。
- **承上启下关系:** 过渡至第 2 节的样本制备、干燥工艺与测试表征条件。
- **原文锚点:** `[minimal_paper_excerpt] p.1 §S1 ¶6`
- **原文引文** (`[minimal_paper_excerpt] p.1 §S1 ¶6`): "Silica aerogels exhibit low thermal conductivity but suffer from severe brittleness during handling."

### S2 2. Materials and Experimental Conditions (p.1-1)

- **逻辑定位 / 目的:** 给出样本量、排除规则、工艺参数与测试前提条件，并披露未报告项。
- **核心内容摘要:** 说明排除 2 个开裂预实验样本后实测 n = 40 个块体，详细规定陈化、常压干燥、热导率及抗压测试条件，同时说明未报告随机化与单样本原始数据。
- **方法与实验条件:**
  - 24 h aging at 323 K in ethanol
  - APD at 353 K for 12 h
  - guarded hot-plate at 298 K, 0.10 atm, dry N2 (RH < 5%)
  - strain rate 1.0 mm/min
- **核心要点:**
  - 4 个纤维素添加梯度：0、5、15、25 wt%，实测共 n = 40。
  - 未报告批次随机化流程及单个样本重复值。
- **承上启下关系:** 为第 3 节 Table 1 的梯度消融数据提供实验条件基准。
- **原文锚点:** `[minimal_paper_excerpt] p.1 §S2 ¶9`
- **原文引文** (`[minimal_paper_excerpt] p.1 §S2 ¶9`): "Sample batch randomization procedures and raw individual sample replicates were not described in this short synthetic note."

### S3 3. Results and Ablation (p.1-1)

- **逻辑定位 / 目的:** 通过 Table 1 对比不同纤维素配比，验证最优配比与过量失效机理。
- **核心内容摘要:** 展示 0/5/15/25 wt% 四组热导率与抗压模量：SC-15 达到最低热导率 14.2 ± 0.6 mW/(m·K) 与 185 ± 11 kPa 模量；SC-25 因纤维连续导热桥导致热导率回升至 17.9 ± 0.8 mW/(m·K)。
- **方法与实验条件:**
  - n = 40 total (10 per group)
  - 298 K, 0.10 atm, dry N2
- **核心要点:**
  - SC-0 到 SC-15：k_eff 由 18.8 ± 0.9 降至 14.2 ± 0.6 mW/(m·K)，模量由 42 ± 5 升至 185 ± 11 kPa。
  - SC-25：模量继续升至 212 ± 14 kPa，但 k_eff 反弹至 17.9 ± 0.8 mW/(m·K)。
- **承上启下关系:** 引出第 4 节对湿度、气压与温度边界条件及总体结论的界定。
- **原文锚点:** `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1); [minimal_paper_excerpt] p.1 §S3 ¶12`
- **原文引文** (`[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)`): "Table 1: Measured effective thermal conductivity (k_eff) and compressive modulus across cellulose loadings at 298 K, 0.10 atm, dry N2 (n = 40 total; 10 per group)."
- **原文引文** (`[minimal_paper_excerpt] p.1 §S3 ¶12`): "Increasing loading further to 25 wt% (SC-25) raises k_eff back to 17.9 ± 0.8 mW/(m·K) because excess cellulose fibers form continuous solid-conduction bridges."

### S4 4. Limitations and Conclusions (p.1-1)

- **逻辑定位 / 目的:** 明确给出两条适用边界条件并总结结论。
- **核心内容摘要:** 限定结论仅在 450 K 以下干燥低压环境中成立，指出常压潮湿空气表现未经测试且高温热解构成上限。
- **方法与实验条件:**
  - Operating temperature < 450 K
  - Dry low-pressure atmosphere (0.10 atm, RH < 5%)
- **核心要点:**
  - 潮湿常压空气性能未测试。
  - 热重分析显示 450 K 以上纤维素分解导致快速失重。
- **承上启下关系:** terminal_section
- **原文锚点:** `[minimal_paper_excerpt] p.1 §S4 ¶14`
- **原文引文** (`[minimal_paper_excerpt] p.1 §S4 ¶14`): "thermogravimetric analysis shows rapid mass loss above 450 K due to cellulose decomposition, limiting operating temperature."

## 4. 条件绑定关键发现与证据台账（Condition-Bound Key Findings）

| ID | 关键发现速览 | 主锚点 | 验证等级 |
|---|---|---|---|
| `F1` | 15 wt% 纳米纤维素交联（SC-15）同时显著降低有效热导率并大幅提升抗压模量。 | `[minimal_paper_excerpt] p.1 §S_Abstract ¶4; [minimal_paper_excerpt] p.1 §S3 ¶12 (+1 more)` | `machine_verified` |
| `F2` | 过量添加纤维素至 25 wt%（SC-25）会形成连续固相导热桥，使热导率较 SC-15 反弹升高。 | `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1); [minimal_paper_excerpt] p.1 §S3 ¶12` | `machine_verified` |

### F1 (`reported` / `machine_verified`)
- **核心论断:** 15 wt% 纳米纤维素交联（SC-15）同时显著降低有效热导率并大幅提升抗压模量。
- **定量证据:** k_eff = 14.2 ± 0.6 vs 18.8 ± 0.9 mW/(m·K) (-24.5%, p < 0.001); compressive modulus = 185 ± 11 vs 42 ± 5 kPa (4.4-fold, n = 10 per group)
- **前置条件与实验范围:** Measured under dry nitrogen (RH < 5%) at 298 K and 0.10 atm; Aged 24 h at 323 K in ethanol and ambient-pressure dried 12 h at 353 K; Compressive modulus measured at 1.0 mm/min strain rate
- **适用边界:** Untested in ambient humid air; degrades rapidly above 450 K due to cellulose pyrolysis.
- **原文回链证据:**
  - `[minimal_paper_excerpt] p.1 §S_Abstract ¶4`: "Across 42 fabricated samples tested at 298 K and 0.10 atm, the optimal hybrid composition (SC-15) achieves an ETC of 14.2 ± 0.6 mW/(m·K), representing a 24.5% reduction compared with pure silica aerogel controls (18.8 ± 0.9 mW/(m·K), p < 0.001)."
  - `[minimal_paper_excerpt] p.1 §S3 ¶12`: "At 15 wt% loading (SC-15), k_eff drops to 14.2 ± 0.6 mW/(m·K) while compressive modulus increases 4.4-fold from 42 ± 5 kPa to 185 ± 11 kPa."
  - `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)`: "Table 1: Measured effective thermal conductivity (k_eff) and compressive modulus across cellulose loadings at 298 K, 0.10 atm, dry N2 (n = 40 total; 10 per group)."

### F2 (`reported` / `machine_verified`)
- **核心论断:** 过量添加纤维素至 25 wt%（SC-25）会形成连续固相导热桥，使热导率较 SC-15 反弹升高。
- **定量证据:** k_eff rises from 14.2 ± 0.6 to 17.9 ± 0.8 mW/(m·K) while compressive modulus increases to 212 ± 14 kPa
- **前置条件与实验范围:** 25 wt% cellulose loading (SC-25); 298 K, 0.10 atm, dry nitrogen (RH < 5%)
- **适用边界:** Demonstrated across discrete loadings (0, 5, 15, 25 wt%); exact percolation threshold between 15 and 25 wt% is not reported.
- **原文回链证据:**
  - `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)`: "| SC-25 | 25 | 17.9 ± 0.8 | 212 ± 14 |"
  - `[minimal_paper_excerpt] p.1 §S3 ¶12`: "Increasing loading further to 25 wt% (SC-25) raises k_eff back to 17.9 ± 0.8 mW/(m·K) because excess cellulose fibers form continuous solid-conduction bridges."

## 5. 规范化知识点与术语表（Canonical Knowledge Points）

| ID | 规范术语 | 别名/缩写 | 类别 | 定义与作用（完整） | 原文锚点 |
|---|---|---|---|---|---|
| `KP1` | **Effective Thermal Conductivity** | ETC; k_eff | `variable` | 气凝胶在给定温度与气压下的表观综合热导率，由防护热板装置测得。 (mW/(m·K)) | `[minimal_paper_excerpt] p.1 §S2 ¶9` |
| `KP2` | **Ambient-Pressure Drying** | APD | `method` | 气凝胶常压干燥工艺（本文中为 353 K 干燥 12 h，干燥前在乙醇中 323 K 陈化 24 h）。 (353 K, 12 h) | `[minimal_paper_excerpt] p.1 §S2 ¶8` |

## 6. 补充契约字段（Additional Contracted Fields）

### `_notice`
ILLUSTRATIVE SYNTHETIC EXAMPLE OUTPUT ONLY — NOT A FORMAL TEST ANSWER.

## 7. 研究边界、未报告项、冲突与不确定性

### 原文未报告项 (`not_reported`)
- **Sample batch randomization procedures and raw individual sample replicates** (`not_reported`) — *已检索词:* `randomization, raw individual sample replicates, supplementary` — *影响说明:* Prevents independent re-computation of p < 0.001 and variance homogeneity checks.
- **Ambient humid-air thermal conductivity (1 atm, typical RH)** (`not_reported`) — *已检索词:* `humid-air, 1 atm, ambient` — *影响说明:* Results cannot be extrapolated to standard building/ambient-air insulation without further testing.

### 材料内部 / 跨材料冲突 (`conflicting`)
- **C1** (`explained_by_scope_difference`): Abstract states 'Across 42 fabricated samples tested at 298 K and 0.10 atm', whereas Section 2 and Table 1 clarify that 2 pilot samples cracked before measurement and only n = 40 monoliths were measured.
  - Abstract implies 42 fabricated samples were tested at 298 K and 0.10 atm. (`[minimal_paper_excerpt] p.1 §S_Abstract ¶4`) — "Across 42 fabricated samples tested at 298 K and 0.10 atm"
  - Section 2 & Table 1 report 2 cracked pilot samples excluded before measurement, leaving n = 40 measured monoliths. (`[minimal_paper_excerpt] p.1 §S2 ¶8`) — "two early pilot samples cracked before measurement and were excluded from Table 1, leaving n = 40 measured monoliths"

### 不确定性与人工复核提示 (`cannot_determine` / `needs_human_review`)
- **Statistical test specification for p < 0.001** (`severity=low`): Abstract reports p < 0.001 without naming the statistical test (e.g., two-sample t-test vs. ANOVA/Tukey) or providing raw replicates. — *涉及锚点:* `[minimal_paper_excerpt] p.1 §S_Abstract ¶4` — *建议人工复核:* Verify statistical test methodology if reusing quantitative significance in a meta-analysis.

## 8. 原文可检索要素、核心原表与缩写索引（Source Index）

### `[minimal_paper_excerpt]` minimal_paper_excerpt.md (`backend=non_pdf(.md)`, `pages=1`, `sections=6`, `paras=14`)
- **原文缩写速查:** `ETC` = effective thermal conductivity ([minimal_paper_excerpt] p.1 §S_Abstract ¶4); `SC-15` = optimal hybrid composition ([minimal_paper_excerpt] p.1 §S_Abstract ¶4); `APD` = ambient-pressure drying ([minimal_paper_excerpt] p.1 §S1 ¶6)
- **表格目录:** `[minimal_paper_excerpt] p.1 §S3 ¶11 (Tab.1)` (?x?, `ok`): Table 1: Measured effective thermal conductivity (k_eff) and compressive modulus across cellulose loadings at 298 K, 0.1

## 9. 自动化核验与独立复核清单（Verification & Auditability）

- **Bound Result SHA-256:** `2f5aaed2a94bfc98312639f7d96b1a01dfb73909b7348030880156dd20877948`
- **Verifier Passed:** `True`
- **Contract OK / Semantic Audit OK:** `True` / `True`
- **Valid Anchors:** `1.0` (32 total)
- **Quote Text Hits (literal text match only):** `1.0` (26 total)
- **Numeric Grounding Rate:** `1.0` (75 checked)
- **Section Coverage / Order Fidelity:** `1.0` / `1.0`
- **Precondition Binding Rate:** `1.0`
- **Warnings by Severity:** `high=0, medium=0, low=0`
- **独立复核命令:** `python3 scripts/verify_notes.py --result result.json --index doc_index.json --plan case_plan.json --output-dir . --strict --verify-rendered`
