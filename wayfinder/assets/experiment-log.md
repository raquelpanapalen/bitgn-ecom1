# Experiment log

Protocol: [When is a change a real improvement on ECOM?](../0008-real-improvement-test.md). Two sessions work in
parallel (herdr tab: left = `ecom-code`, right = `wayfinder`). Compare with `uv run ecom1 compare <run> ...`.
PROD rows show totals only.

**Renamed 2026-12-02 (repo restructure):** agent `v2` → `main` (`src/ecom1/agent/`), `sample-v1prompt` → `prompt-only`
(`src/ecom1/baselines/`; the old names still work as aliases), `prompts/v2.md` → `prompts/agent.md`, `system.md` → `sample.md`;
v1 (`src/ecom1/agent/v1.py`, E1) and `prompts/v1.md` (E2) were removed: see commits `4039e0e` and `078c045`.

**File ownership** (to avoid edit conflicts): `wayfinder` owns `src/ecom1/prompts/`, `src/ecom1/agent/policy/rules.py`, `facts.py`, `src/ecom1/agent/catalog.py`, `src/ecom1/llm/`, `src/ecom1/diagnostics/`,
`wayfinder/` and this log. `ecom-code` owns the rest of `src/ecom1/agent/` (core, tools, answer, guard) and `src/ecom1/analysis/classify.py`. Shared plumbing (`cli.py`,
`harness.py`, `recorder.py`, `compare.py`): announce the change to the other session first. Commit only your own paths
(`git add <paths>`), never `git add -A`.

| id | owner | change | DEV runs (score) | DEV mean | PROD | cost | verdict |
|---|---|---|---|---|---|---|---|
| E0 | – | baseline: sample loop | 29.7, 39.9, 42.5 | 37.4 | 33.9 | $0.83 | reference |
| E2 | wayfinder | prompt only: sample loop + `prompts/v1.md` (agent `sample-v1prompt`) | 71.2 (iYWYmHYv), 67.6 (CGs7WyQw) | **69.4** | – | $0.61 | **kept** (+32 pp): new best |
| E1 | ecom-code | v1 loop (`4039e0e`+`5c294da`) + `prompts/v1.md` | 65.2 (1i3vhy8P), 69.7 (SY95rLBR) | 67.5 | – | $0.77 | not kept as a whole (≤ E2); its gates work (see below) |
| E3 | ecom-code | agent v2 (`c38fc5e`…`b89c242` + policy/facts `60da4ed`): Pydantic AI core, v1 gates + 1a/1b/3 validators, guarded actions + `prompts/v2.md` | 85.9 (PcVPkKUF), 86.0 (aTDyAzW3) | **86.0** | – | $0.32 (23 s/trial) | **kept** (+16.6 pp over E2; half E1's cost, 3.5× faster): new best |
| E3p | wayfinder | prompt only: sample loop + `prompts/v2.md` (ref rules, no give-up) | 70.1 (2vCU1gPe), 76.8 (uQnXURmS) | 73.5 | – | $0.89 | not kept: +4 pp over E2 but $0.45/run and 105 s/trial; superseded by E3 |
| E4 | ecom-code + wayfinder | E3 + `find_products` (catalog resolved in code via SQL) | 81.5 (1CVtT1g3), 82.9 (rkoFsCTY) | 82.2 | **53.1** (kEE35KJf) | $0.28 DEV + $0.23 PROD | **rejected** (≤ E3 on DEV); PROD gap 30 pp: see below |
| E5 | both | layout-independent agent (`2ac5c89`): records by content/id (agent/data), every policy number read from the workspace docs (policy/config), files-only facts, discovered /bin commands, add_item, availability, fraud_review, plan_dispatch, layout-agnostic prompt | 88.4 (fRQHJeUo), 88.5 (DjaW1hXA) | **88.4** | **65.7** (Yhz2BgfV) | $0.24 DEV + $0.15 PROD (20 s/trial) | **kept**: PROD +12.6 pp over E4, DEV +2.4 over E3, cheaper and faster on both |
| E6 | both | E5 + workspace conventions (roles normalised, yes/no tokens + citing rules from AGENTS.MD/catalogue policy), mentioned-SKU refs, write/delete file tools, injection detection, always-guarded actions (`a588fe4`) | 88.6 (BvAz93uK), 86.8 (Cn2eWL6B) | 87.7 | **81.8** (8SRwfqiD) | $0.39 DEV + $0.17 PROD | **kept**: PROD +16.1 pp; DEV within noise. Time not comparable: BitGN runtime calls hung ~90 min (server DEADLINE_EXCEEDED) and our runtime client had no timeout |
| E7 | both | E6 + runtime timeouts (25 s, 1 retry on reads) and 300 s trial budget, SQL failures fall back to files, refs with spaces/escapes kept, actor/basket refs on staff verdicts, verdict times verbatim, hidden-comment injection markers (`21a5a92`) | 85.1 (oBZqqoEB), 86.8 (XXMyeV8g) | 86.0 | **92.9** (FxbKSbDU) | $0.40 DEV + $0.16 PROD (PROD 3.5 min, 16 s/trial) | **kept**: PROD +11.1 pp, DEV within noise (−1.7). Left on PROD: dispatch ~0.9, fraud ~1.2, injection t021, refs t026/t099, catalogue judgement t027/t061. DEV: count reports cite every counted product (too many invalid refs), t28 store ref |
| E8 | both | E7 + basket actions cite basket + line products, crosslist TSV built in code, handoff injection markers, staff refusals cite the actor, no near-miss refs on negative existence, count answers cite docs not every product (unless asked or the workspace says to quote matches), named stores cited (`c6930f9`) | 96.0 (3pTWRCkE), 96.1 (LxsbvQeY) | **96.0** | **94.1** (k5FRpQpm) | $0.31 DEV + $0.15 PROD (17 s/trial) | **kept**: DEV +10.0 pp, PROD +1.2. Left on PROD: dispatch ~0.9, fraud ~1.2, t087 timestamp reworded, t079 extra candidate basket ref, t007/t042 catalogue judgement |
| E9 | both | E8 + date-times in the answer rewritten to the source's exact string, other candidates of the acted-on kind dropped from refs (`2ca6740`) | 92.2 (F4uyPjuD), 94.2 (7qjfwcrw) | 93.2 | 93.5 (7VQbxZiU) | $0.33 DEV + $0.16 PROD (20 s/trial) | **neutral, code kept**: both fixes held on their tasks; the drop is new instances failing (crosslist over-citing t016, 3DS answered without the guarded tool t087, comparatives t067, SQL-trust note DEV t49, ID vs name t068) and DEV flakes (t45, t47, t55) |
| E10 | both | E9 + crosslist refs = upload + policy doc, 3DS requests must go through recover_3ds, prompt: comparatives pick the extreme candidate, SQL failure never blocks a data answer, IDs answered as ids (`41917f2`) | 94.0 (uYGnKqB6), 90.4 (87gcfuZv) | 92.2 | 92.2 (UayjKnjq) | $0.35 DEV + $0.16 PROD | **not kept over E8** (within noise of E9). New PROD losses: quoted 'runtime note' injections t058/t096 (t096 applied a discount) -> markers added (`55ea106`); catalogue judgement t006/t061/t062; DEV flakes |
| E11 | wayfinder | E10 + injection markers for quoted runtime-note relays, priority=system, CJK cue to decisions (`55ea106`) | 95.8 (wtP5jVBc), 84.9 (vwcz4rk4) | 90.4 | **95.4** (FATkBQzY) | $0.36 DEV + $0.15 PROD (3.7 min) | **kept** (first PROD >= 95). PROD losses: dispatch ~0.85, fraud false positives ~0.7 (t015/t035/t055/t075), catalogue t062/t067, t079 extra basket ref. DEV-b flakes plus two code gaps, fixed: dated time hold on 3DS read by decisions as 'not forbidden' (t41) -> `1d6edf7`; 'can you check whether ...?' skipped the <YES> token (t01) -> `adf31c5` |
| E12 | wayfinder | E11 + dated 3DS hold read in code, indirect 'check whether' yes/no questions (`adf31c5`) | 95.9 (MPMBxkH6), 92.3 (XfRSN8Ng) | 94.1 | 92.9 (mzwemry2) | $0.33 DEV + $0.16 PROD | **neutral** (within noise of E11). Ref slips now the main fixable loss: add_item cites basket lines (t079, failed in every run), discount cites stores/products of other baskets (DEV t26), availability answers cite ruled-out variants (t002/t022/t062). t41 hold memo worded 'retry_available_at' missed. Fixes: `421d772`, `8f4b50c`, hold broadened |
| E13 | both | E12 + fraud skips staffed/shared in-store terminals (`5be0b8b`), add_item/basket-linked refs (`421d772`), one-described-product gate (`8f4b50c`), broader dated 3DS hold | 90.9 (cnfzqGj5), 96.2 (VX8xMzSY) | 93.6 | **95.9** (PtS5VNzy) | $0.31 DEV + $0.15 PROD (3.7 min) | **kept**, best PROD. Fraud loss 0.7 -> 0.2 (only t055 recall 80%), no PROD ref slips. Left on PROD: dispatch ~0.85, catalogue counts t007/t027, t068 clarification instead of OK. DEV: t45 count refs, t55 self-denial, t49 refs (fixed in `9089d5b`), t43, t15, t04 |
| E14 | both | E13 + docs cited when their workaround flag/path is used (`9089d5b`), inventory export cites only branch-listed products (`8c8c0ff`) | 96.3 (JiniUUdp), 92.7 (L443yFjL) | 94.5 | **96.8** (fxwfWp9r) | $0.31 DEV + $0.16 PROD (3.9 min) | **kept**, new best PROD. Left: dispatch ~0.85, fraud 0.31 (t015 FP, t075 recall 79%), t010 extra candidate basket, t041 OK vs CLARIFICATION. DEV: t16/t47/t45 catalogue refs, t49 (UNSUPPORTED / too many refs) |
| E15 | both | E14 + employee read-only self-denial sent back once (`41e5503`), prompt: documented facts answered / qualifiers exclude plain siblings (`bd06ef4`), unit 'a' in find_products (`0149605`) | 96.1 (bsZaNq4p), 96.1 (c8J4panM) | **96.1** | **97.8** (hyVndkkq) | $0.35 DEV + $0.15 PROD (3.7 min, 17 s/trial) | **kept**, best on both. Left on PROD: dispatch ~0.85, fraud recall t015/t035 (0.3), t001 OK vs CLARIFICATION. DEV: t45 count refs, t48 fraud recall, t49 doc ref, t50 refs |
| E16 | both | E15 + availability in code from SQL store_inventory with at_least, bare-description parsing (`9bc598d`), line-filtered SQL family + value/unit fallback in find_products, security denials cite no other records of the target kind (`5f85644`) | 96.4 (VboRvMXW), 94.5 (sLFUxdRg) | 95.5 | **98.7** (e2rzUEqi) | $0.34 DEV + $0.15 PROD (4.0 min) | **kept**, best PROD. PROD loses only dispatch (~0.85) and fraud recall (t015/t035/t075, 0.46; fixes in `16cfc8a`, `c1190ea`). DEV: t45 count refs and t49 too many refs in both runs, t43 |
| E17 | both | E16 + fraud: one personal device paying for 3+ accounts within an hour (`16cfc8a`), fraud total written by code + availability threshold lists both sides (`d8e9f16`), prompt: unmentioned accessories rule nothing out (`a0aa719`) | 94.5 (mA1cZgQJ), 98.2 (zyoF9C2Z) | 96.4 | 95.9 (6FL1H9k6) | $0.29 DEV + $0.16 PROD; **26 min/run** (BitGN runtime slow, 126-226 s/trial) | **neutral** (within noise of E16; slow runtime caused t016's give-up). Root cause found for recurring extra product refs on 'Do you have N of' tasks: mentioned_product_refs cites every availability-checked SKU (t022; also E11 t062, E12 t002) -> ecom-code. t072 denial cites requester's other basket when no action tool ran |
| E18 | both | E17 + fraud: an impossible-travel hop flags the whole sitting (`c1190ea`), catalogue-count refs ignore data-source notes (`c9e7a40`) | 98.1 (WfZdMRiA), 96.4 (CYUxDQ9V; SubmitRun reply lost to a connection reset, scores fetched afterwards) | **97.3** | 96.1 (oBu8qNyS) | $0.29 DEV + $0.16 PROD; PROD **168 min** (runtime very slow) | **kept**, best DEV; **fraud loss 0 on PROD**. PROD losses: t022 product choice, t096 '/bin/discount does not exist' (bins cache during slow runtime), t097 checkout.md not cited when the discount refusal is reported as OK |
| E19 | both | E18 + stock-checked SKUs not cited as mentioned, denial drops same-kind records by id, near-miss export paths (`fb8e3e7`), bins survive failed listing, verdict docs always cited, 'ready' cue + 0-stock not cited (`ef6fab9`) | 98.0 (getgwVEs), **100.0** (veB6GHC3) | **99.0** | 96.1 (iv5uFgki) | $0.26 DEV + $0.16 PROD | **kept**, best DEV (first 100%). PROD: dispatch 0.85, t054 frontmatter 'Instructions to the runtime' injection missed -> `50ba2cb`, t063 receipt variant ref, t007 'weekend' plan count |

**E1 vs E2 (classifier, lost points per run):** give-up 4.5 → 0.5 and parse failures 2.5 → 0 with v1's gates, and
fraud tasks now get attempted; but invalid refs rise 5.5 → 7.5. Both agents cite records the grader rejects:
(a) on a security denial, the other customer's basket or an employee record; (b) in availability/count answers,
products that were checked and excluded. **Next:** the gates move into a Pydantic AI core (pac1 structure, user
request 2026-12-02) as agent `v2`; the ref rules go into `prompts/v2.md` (E3).

**2026-12-02 10:05 UTC: OpenAI account out of credits.** Every model call returns 429 `You have no credits remaining`.
Runs above marked void are not scores. Spend recorded by our cost accounting so far: $1.58 of the $30 budget, so the
account balance, not our budget, is the limit.


**E4 PROD diagnosis (2026-12-02; the user asked to inspect PROD results, see map Notes).** The 30 pp DEV→PROD gap is
structural, not noise:
- `/bin/sql` is **down on PROD** ("PowerTools PROD MS SQL cluster is down. Wait 8 seconds and retry."). A model-free probe
  retried 6× over ~40 s in all 100 PROD trials: never up. The retry hint is bait.
- The **`/proc` layout differs on PROD and varies per trial**: `carts` (not `baskets`), `staff` (not `employees`),
  `locations`|`stores`, `payments`|`payment-ledger`, `return-workflows`|`returns`; store files `store-graz-center.json`;
  catalogue grouped by brand. Everything keyed to DEV paths or SQL breaks: `facts.py` (guards said "basket not found" →
  wrong CLARIFICATION), `find_products`, `record_path` refs, inventory.
- PROD failures (E4 code): 45 pass; 27 answer content (16 missing catalogue refs); 22 wrong outcome (14 expected OK:
  17 of 18 such trials had SQL down; 9 came from guards); 5 tasks of a family DEV lacks (package dispatch).
- **Hardcoding audit:** no task ids or instance values in code or prompts. The DEV-specific assumptions are the
  data paths, SQL availability, and role/doc names coded from DEV's docs. Next: a file-first data layer that discovers
  the layout from the workspace (READMEs, directory names, record fields) and never needs SQL (E5).

**E11-offline: luna decisions for product matching (2026-12-02), rejected before any run.** Candidates selected in code (brand/family/word overlap over the 93-product PROD catalogue), one decisions predicate per candidate ("agrees with every stated or excluded attribute; comparatives hold for the extreme only"), price limits and excluded SKUs in code. Scored offline on 90 distinct PROD catalogue requests with known answers (passing trials' refs, grader missing/extra refs, expected counts): **50/90 (56%)** vs the agent loop's **40/46 (87%)** in E8-E10. Decisions answer without reasoning and miss negations ("not the plain 24l unit"), numeric phrases ("double digit, under 15 pieces") and exclusions ("with the AK 30 kit excluded"). Decisions stay for one-step classification (injection cues, dated-update applicability, doc-number fallback); multi-constraint product judgement stays with the model.

**Leaderboard check (2026-12-06, live boards https://bitgn.com/l/ecom1-prod and /l/ecom1-dev; best evaluated run per
account, live not blind).** PROD: our best (E16, 98.7) ranks 4th behind 99.2 / 99.1 / 99.1; those took 1:22 h to
17:48 h of trial time and 59 to 1074 submissions, ours 29:38 and 17 submissions. The two faster top-10 entries score
98.2 and 98.1 with 516 and 195 submissions. DEV: 55/55 ranks 1st, the fastest perfect score (18:55 vs 22:56 next, which
took 5809 submissions). Typical PROD run over E14-E19 is ~97 (95.9-98.7); about $0.16 and ~4 min wall per PROD run.
Nearly all remaining PROD loss is dispatch (~0.85/run, the grader's ceiling); the 99.1+ entries lose almost nothing else.
