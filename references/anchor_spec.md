# Source Anchor Specification & Verification Rules (找得回)

Every critical claim, numerical metric, method precondition, section summary, and knowledge point MUST carry a verifiable anchor linking back to the exact source location.

---

## 1. Canonical Anchor String Syntax

```text
[<doc_id>] p.<pdf_page> §<sec_id> ¶<para_idx>
```

Optional qualifiers when applicable:
- **Dual page numbering** (whenever journal/book `printed_page != pdf_page`):
  ```text
  [paper] p.3(printed p.414) §S2.1 ¶24
  ```
- **Specific figure, table, or equation**:
  ```text
  [paper] p.5 §S3.2 ¶41 (Tab.2)
  [paper] p.6 §S3.3 ¶52 (Fig.3)
  [paper] p.4 §S2.2 ¶31 (Eq.4)
  ```

---

## 2. Structured Anchor Object Schema

Inside JSON fields (`anchors[]` or `evidence[]`), use this machine-verifiable structure:

```json
{
  "anchor": "[paper] p.4(printed p.415) §S2.1 ¶28",
  "doc_id": "paper",
  "pdf_page": 4,
  "printed_page": "415",
  "sec_id": "S2.1",
  "para_idx": 28,
  "element_ref": "Tab.1",
  "verbatim_quote": "All experiments were run with batch size 32 and learning rate 1e-4 across 5 random seeds."
}
```

### Rules for High-Reliability Anchors
1. **`pdf_page` is ALWAYS the 1-indexed physical page in the PDF** (matching `/app/work/chunks/<doc_id>/*.txt`). Never substitute the journal's `printed_page` into `pdf_page`! Record `printed_page` separately when it differs.
2. **Copy `doc_id`, `pdf_page`, `sec_id`, and `para_idx` directly from the anchor header in `/app/work/chunks/`** — never estimate page or paragraph numbers from memory.
3. **`verbatim_quote` MUST stay in the source paper's original language.** If writing Chinese notes for an English paper, write the explanation in Chinese and keep `verbatim_quote` in exact English from the source paragraph so `verify_notes.py` verifies it deterministically.
4. **Ideal quote length:** 10–40 words (or 15–80 CJK characters) — long enough to uniquely identify the supporting clause/number, concise enough to avoid noise.
5. **Ellipsis bridging (`...`):** Allowed when bridging a parenthetical clause within the SAME paragraph/page (`"Our method achieves 94.2% ... on the held-out test set"`). `verify_notes.py` checks that EVERY segment appears in exact chronological order on the cited page/block!

---

## 3. Four-Tier Literal Quote Verification & Strict `para_idx` Rule (`verify_notes.py`)

**Important Distinction:** Quote verification proves **literal text appearance** in the cited source block — it does NOT by itself prove semantic claim accuracy (direction, group assignment, unit, or preconditions are audited separately in `semantic_audit` and via the mandatory per-finding blind reread!).

When `para_idx` is explicitly declared on an anchor, `verify_notes.py` checks that exact paragraph (plus `para_idx + 1` only if `continues_next` is flagged across a page/column break). If the quote is NOT in the declared `para_idx` and instead lives in a different paragraph on the same page or another page, `verify_notes.py` **fails the anchor** and prints an exact relocation hint (`Fix -> para_idx=...`) instead of silently passing! When `total_quotes == 0` or `numbers_checked == 0`, rates report `None` (`N/A`), never `1.0`.

Four progressive literal-text tiers:
1. **`exact`**: Literal substring match against extracted source text.
2. **`normalized_exact`**: Exact match after normalizing PDF ligatures (`ﬁ`->`fi`), line-wrap hyphenation (`inter-\nnational`->`international`), smart quotes/dashes, whitespace runs, table pipes, and spurious CJK inter-character spaces.
3. **`ellipsis_verified`**: Splits on `...` / `…` / `[...]` and confirms every segment occurs in strict order within the cited paragraph/page range.
4. **`compact_verified` / `ellipsis_compact_verified`**: Punctuation-tolerant alphanumeric/CJK match (requires ≥ 12 compact chars) to tolerate minor PDF math punctuation spacing artifacts.

### Auto-Relocation on Miss
If a quote fails all four tiers on the cited `pdf_page` / `para_idx`, `verify_notes.py` automatically searches the entire `doc_index.json`. If the quote exists on a different page/paragraph (e.g., off-by-one page drift), it emits a precise relocation hint:
```text
Quote page/block mismatch at $.key_findings[2].anchors[0]: not on cited p.5 ¶40,
FOUND at [paper] p.6 §S3.2 ¶47 (normalized_exact).
```
Update the anchor to the verified location and re-run `verify_notes.py --strict`!

---

## 4. Numeric Grounding Audit

For every object containing both a claim/finding/result/metric string and an anchor, `verify_notes.py` extracts numeric values (integers, decimals, percentages, scientific notation, thousand-separated counts) and checks whether each number appears in the cited paragraph(s)/page text (allowing exact formatting equivalence such as `4,500` == `4500` and `94.2%` == `0.942`). Any ungrounded number triggers an immediate warning for double-checking.
