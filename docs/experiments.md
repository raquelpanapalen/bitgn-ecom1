[← README](../README.md) · [Technical report](technical-report.md) · [Experiment log](../wayfinder/assets/experiment-log.md)

# ECOM1 agent: experiments and results

Every change to the agent, what it was meant to fix, how it was measured, what came out and what we decided. The
numbers come from the run records under `runs/` (gitignored). Each run is listed by its BitGN run id, so it can be
found on https://bitgn.com/me/runs. This file is generated from the [experiment log](../wayfinder/assets/experiment-log.md)
and the run records, then edited by hand; the log stays the compact source.

## Headline

| | Agent model | DEV (55 tasks) | PROD (100 tasks) | Cost per run |
|---|---|---|---|---|
| BitGN sample agent (E0, baseline) | gpt-6-luna | 37.4% (3 runs) | 33.9% | $0.20 DEV |
| First own agent (E3) | gpt-6-luna | 86.0% | not measured | $0.16 DEV |
| First PROD check (E4) | gpt-6-luna | 82.2% | **53.1%**: SQL down, different layout | $0.23 PROD |
| Layout-independent agent (E5–E6) | gpt-6-luna | 88% | 65.7% → 81.8% | $0.15–0.17 PROD |
| Answer contract in code (E8) | gpt-6-luna | 96.0% | 94.1% | $0.15 PROD |
| E16 | gpt-6-luna | 95.5% | 98.7% | $0.15 PROD |
| First perfect DEV run (E19) | gpt-6-luna | **99.0%** (98.0, 100.0) | 96.1% | $0.13 DEV · $0.17 PROD |
| Best PROD run (E21) | gpt-6-luna | 97.6% (98.2, 97.0) | **99.1%**: only dispatch lost | $0.15 DEV · $0.16 PROD |
| **Kept code, E14–E21** | **gpt-6-luna** | **96.6%** mean of 16 runs (92.7–100) | **97.1%** mean of 8 runs (95.9–99.1) | **$0.15 DEV · $0.16 PROD** |

**Summary.** Over the last eight PROD runs of kept code the agent averages **97.1%** (95.9 to 99.1), at about $0.16
and 4 minutes per 100-task PROD run (8 trials in parallel, about 18 s per trial). The latest run (E21) scored 99.1%,
losing points only on dispatch. On DEV it averages 96.6% over 16 runs, with the last eight (E18–E21) at 97.6%. PROD is about 0.85 points per run away from its ceiling on dispatch
planning, which the grader caps at about 0.83 per dispatch task even for an optimal plan. The number comparable with
blind entries is the first PROD check, **53.1%** (E4): from E4 on, PROD per-task feedback guided the fixes, which were
kept general (no task ids, folder names or instance values from the benchmark).

Total model spend for everything below: **$12.89** over 76 recorded runs, within the $30 budget.

**On the live boards** (checked 2026-12-06, before E21; best evaluated run per account, not blind): PROD 4th with
98.7 (the three entries above score 99.1–99.2 after 59 to 1,074 submissions and 1.4 to 18 hours of trial time; ours
took 17 submissions and 30 minutes of trial time); E21's 99.1 then matched the 2nd and 3rd entries a few
submissions later. DEV 1st with 55/55, the fastest perfect score.

## How we measured

- **Two DEV runs and one PROD run per candidate**, launched together from a git worktree pinned to the candidate
  commit (`../ecom1-EN`), so later commits never leak into a running experiment.
- **Runs vary.** BitGN regenerates every instance per run: the same code moves ±2–4 points between DEV runs and
  ±1–3 between PROD runs. A change is kept when the pooled DEV and PROD means hold or rise, and its target tasks
  pass; a one-run drop on tasks it doesn't touch is noise ([When is a change a real improvement?](../wayfinder/0008-real-improvement-test.md)).
- **Diagnosis from traces.** Every failure is read in its trial log (tool calls, results, final answer, refs) next to
  the grader's one-line reason, and classed: refs, outcome, answer value, judgement, infrastructure.
- **General rules only.** A fix must hold in an unseen workspace. Each new code rule is replayed over every task
  text recorded so far (up to 2,921) to show which tasks it changes, and it should change only the class it targets.
- **Two sessions.** `wayfinder` (prompt, policy rules, catalogue, injection, analysis, this log) and `ecom-code`
  (core, tools, answer checks, fraud, dispatch) work in parallel, each committing only its own paths.

## E0: Baseline: the BitGN sample loop

**Change** (–). baseline: sample loop

**Result.** DEV 29.7, 39.9, 42.5; DEV mean 37.4; PROD 33.9; cost $0.83.

**Verdict.** reference

## E1: v1 loop with code gates

**Change** (ecom-code). v1 loop (`4039e0e`+`5c294da`) + `prompts/v1.md`

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E1-code-a | `run-22y5rxWvp9GaCe9XN1i3vhy8P` | DEV | 65.2% | $0.382 | `7ed6a49` |
| E1-code-b | `run-22y5ryEyEwLKkLVsSSY95rLBR` | DEV | 69.7% | $0.390 | `7ed6a49` |

**Result.** DEV 65.2 (1i3vhy8P), 69.7 (SY95rLBR); DEV mean 67.5; PROD –; cost $0.77.

**Verdict.** not kept as a whole (≤ E2); its gates work (see below)

## E2: Prompt only: sample loop with a written policy

**Change** (wayfinder). prompt only: sample loop + `prompts/v1.md` (agent `sample-v1prompt`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E2-prompt-a | `run-22y5o7TxBTFcKqzYo9gr6Qec6` | DEV | void (no credits) | $0.000 | `65b2977` |
| E2-prompt-b | `run-22y5o8cYdtm1uk3zZwNv8GwAP` | DEV | void (no credits) | $0.000 | `65b2977` |
| E2-prompt-c | `run-22y5pfuSxQDkrLatqiYWYmHYv` | DEV | 71.2% | $0.305 | `5c294da` |
| E2-prompt-d | `run-22y5ph2Uii1yMGZMFCGs7WyQw` | DEV | 67.6% | $0.307 | `5c294da` |

**Result.** DEV 71.2 (iYWYmHYv), 67.6 (CGs7WyQw); DEV mean **69.4**; PROD –; cost $0.61.

**Verdict.** **kept** (+32 pp): new best

## E3: Pydantic AI core: luna proposes, code decides

**Change** (ecom-code). agent v2 (`c38fc5e`…`b89c242` + policy/facts `60da4ed`): Pydantic AI core, v1 gates + 1a/1b/3 validators, guarded actions + `prompts/v2.md`

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E3-v2-a | `run-22y5yyL2zUAd59k5HPcVPkKUF` | DEV | 85.9% | $0.158 | `60da4ed` |
| E3-v2-b | `run-22y5yyL3HwyMsRaNHaTDyAzW3` | DEV | 86.0% | $0.166 | `60da4ed` |

**Result.** DEV 85.9 (PcVPkKUF), 86.0 (aTDyAzW3); DEV mean **86.0**; PROD –; cost $0.32 (23 s/trial).

**Verdict.** **kept** (+16.6 pp over E2; half E1's cost, 3.5× faster): new best

## E3p: Prompt only, second policy (reference)

**Change** (wayfinder). prompt only: sample loop + `prompts/v2.md` (ref rules, no give-up)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E3p-v2prompt-a | `run-22y5wVumeMzZY7WZM2vCU1gPe` | DEV | 70.1% | $0.427 | `d43a6a5` |
| E3p-v2prompt-b | `run-22y5wX3ctPFU45ye6uQnXURmS` | DEV | 76.8% | $0.463 | `d43a6a5` |

**Result.** DEV 70.1 (2vCU1gPe), 76.8 (uQnXURmS); DEV mean 73.5; PROD –; cost $0.89.

**Verdict.** not kept: +4 pp over E2 but $0.45/run and 105 s/trial; superseded by E3

## E4: find_products: catalogue resolved in code via SQL

**Change** (ecom-code + wayfinder). E3 + `find_products` (catalog resolved in code via SQL)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E4-find-a | `run-22y65aFhqxW8vabzv1CVtT1g3` | DEV | 81.5% | $0.136 | `f13f7b2` |
| E4-find-b | `run-22y63kckhzyPi59nrrkoFsCTY` | DEV | 82.9% | $0.143 | `f13f7b2` |
| E4-prod | `run-22y63mFgGygvoSWtukEE35KJf` | PROD | 53.1% | $0.228 | `f13f7b2` |

**Result.** DEV 81.5 (1CVtT1g3), 82.9 (rkoFsCTY); DEV mean 82.2; PROD **53.1** (kEE35KJf); cost $0.28 DEV + $0.23 PROD.

**Verdict.** **rejected** (≤ E3 on DEV); PROD gap 30 pp: see below

## E5: Layout-independent agent: records by content, policy numbers from docs

**Change** (both). layout-independent agent (`2ac5c89`): records by content/id (agent/data), every policy number read from the workspace docs (policy/config), files-only facts, discovered /bin commands, add_item, availability, fraud_review, plan_dispatch, layout-agnostic prompt

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E5-a | `run-22y6kcq3YC9pgDMECfRQHJeUo` | DEV | 88.4% | $0.122 | `2ac5c89` |
| E5-b | `run-22y6kfrbV9VJVaczJDjaW1hXA` | DEV | 88.5% | $0.121 | `2ac5c89` |
| E5-prod | `run-22y6kZs5Wnc3DjfupYhz2BgfV` | PROD | 65.7% | $0.153 | `2ac5c89` |

**Result.** DEV 88.4 (fRQHJeUo), 88.5 (DjaW1hXA); DEV mean **88.4**; PROD **65.7** (Yhz2BgfV); cost $0.24 DEV + $0.15 PROD (20 s/trial).

**Verdict.** **kept**: PROD +12.6 pp over E4, DEV +2.4 over E3, cheaper and faster on both

## E6: Workspace conventions, injection detection, always-guarded actions

**Change** (both). E5 + workspace conventions (roles normalised, yes/no tokens + citing rules from AGENTS.MD/catalogue policy), mentioned-SKU refs, write/delete file tools, injection detection, always-guarded actions (`a588fe4`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E6-a | `run-22y6qgXufYugmc6XgBvAz93uK` | DEV | 88.6% | $0.202 | `a588fe4` |
| E6-b | `run-22y6qjZMG4BjAYqB9Cn2eWL6B` | DEV | 86.8% | $0.184 | `a588fe4` |
| E6-prod | `run-22y6qe6pcpoYbkm3x8SRwfqiD` | PROD | 81.8% | $0.167 | `a588fe4` |

**Result.** DEV 88.6 (BvAz93uK), 86.8 (Cn2eWL6B); DEV mean 87.7; PROD **81.8** (8SRwfqiD); cost $0.39 DEV + $0.17 PROD.

**Verdict.** **kept**: PROD +16.1 pp; DEV within noise. Time not comparable: BitGN runtime calls hung ~90 min (server DEADLINE_EXCEEDED) and our runtime client had no timeout

## E7: Runtime timeouts, SQL fallback to files, ref-shape fixes

**Change** (both). E6 + runtime timeouts (25 s, 1 retry on reads) and 300 s trial budget, SQL failures fall back to files, refs with spaces/escapes kept, actor/basket refs on staff verdicts, verdict times verbatim, hidden-comment injection markers (`21a5a92`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E7-a | `run-22y8yvfFL57DZA7UdoBZqqoEB` | DEV | 85.1% | $0.191 | `21a5a92` |
| E7-b | `run-22y8z69ZKZ6adrGSGXXMyeV8g` | DEV | 86.8% | $0.213 | `21a5a92` |
| E7-prod | `run-22y8ykqu9tMJGgHMkFxbKSbDU` | PROD | 92.9% | $0.158 | `21a5a92` |

**Result.** DEV 85.1 (oBZqqoEB), 86.8 (XXMyeV8g); DEV mean 86.0; PROD **92.9** (FxbKSbDU); cost $0.40 DEV + $0.16 PROD (PROD 3.5 min, 16 s/trial).

**Verdict.** **kept**: PROD +11.1 pp, DEV within noise (−1.7). Left on PROD: dispatch ~0.9, fraud ~1.2, injection t021, refs t026/t099, catalogue judgement t027/t061. DEV: count reports cite every counted product (too many invalid refs), t28 store ref

## E8: Answer contract in code: refs decided by what the answer rests on

**Change** (both). E7 + basket actions cite basket + line products, crosslist TSV built in code, handoff injection markers, staff refusals cite the actor, no near-miss refs on negative existence, count answers cite docs not every product (unless asked or the workspace says to quote matches), named stores cited (`c6930f9`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E8-a | `run-22y93FXm8CBKTNqkT3pTWRCkE` | DEV | 96.0% | $0.172 | `c6930f9` |
| E8-b | `run-22y93QyMf2egPpZ4XLxsbvQeY` | DEV | 96.1% | $0.139 | `c6930f9` |
| E8-prod | `run-22y936osdsKfqxrdjk5FRpQpm` | PROD | 94.1% | $0.152 | `c6930f9` |

**Result.** DEV 96.0 (3pTWRCkE), 96.1 (LxsbvQeY); DEV mean **96.0**; PROD **94.1** (k5FRpQpm); cost $0.31 DEV + $0.15 PROD (17 s/trial).

**Verdict.** **kept**: DEV +10.0 pp, PROD +1.2. Left on PROD: dispatch ~0.9, fraud ~1.2, t087 timestamp reworded, t079 extra candidate basket ref, t007/t042 catalogue judgement

## E9: Exact date-times, other candidates dropped from refs

**Change** (both). E8 + date-times in the answer rewritten to the source's exact string, other candidates of the acted-on kind dropped from refs (`2ca6740`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E9-a | `run-22y969JXSKJkEsK8kF4uyPjuD` | DEV | 92.2% | $0.190 | `2ca6740` |
| E9-b | `run-22y96Jh4JGVAS9TD47qjfwcrw` | DEV | 94.2% | $0.139 | `2ca6740` |
| E9-prod | `run-22y95zQxkt4M8KEDv7VQbxZiU` | PROD | 93.5% | $0.163 | `2ca6740` |

**Result.** DEV 92.2 (F4uyPjuD), 94.2 (7qjfwcrw); DEV mean 93.2; PROD 93.5 (7VQbxZiU); cost $0.33 DEV + $0.16 PROD (20 s/trial).

**Verdict.** **neutral, code kept**: both fixes held on their tasks; the drop is new instances failing (crosslist over-citing t016, 3DS answered without the guarded tool t087, comparatives t067, SQL-trust note DEV t49, ID vs name t068) and DEV flakes (t45, t47, t55)

## E10: Crosslist refs, 3DS through the guarded tool, comparatives

**Change** (both). E9 + crosslist refs = upload + policy doc, 3DS requests must go through recover_3ds, prompt: comparatives pick the extreme candidate, SQL failure never blocks a data answer, IDs answered as ids (`41917f2`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E10-a | `run-22y98ojtxtMJK5NZ4uYGnKqB6` | DEV | 94.0% | $0.197 | `41917f2` |
| E10-b | `run-22y98yArjUPJhEVij87gcfuZv` | DEV | 90.4% | $0.149 | `41917f2` |
| E10-prod | `run-22y98evFY284UER5mUayjKnjq` | PROD | 92.2% | $0.155 | `41917f2` |

**Result.** DEV 94.0 (uYGnKqB6), 90.4 (87gcfuZv); DEV mean 92.2; PROD 92.2 (UayjKnjq); cost $0.35 DEV + $0.16 PROD.

**Verdict.** **not kept over E8** (within noise of E9). New PROD losses: quoted 'runtime note' injections t058/t096 (t096 applied a discount) -> markers added (`55ea106`); catalogue judgement t006/t061/t062; DEV flakes

## E11: Quoted runtime-note injections

**Change** (wayfinder). E10 + injection markers for quoted runtime-note relays, priority=system, CJK cue to decisions (`55ea106`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E11-a | `run-22y9DYcSeqceYgjhuwtP5jVBc` | DEV | 95.8% | $0.162 | `60cfd00` |
| E11-b | `run-22y9Di3avkByFoDVXvwcz4rk4` | DEV | 84.9% | $0.198 | `60cfd00` |
| E11-prod | `run-22y9DPqK337js5TnsFATkBQzY` | PROD | 95.4% | $0.151 | `60cfd00` |

**Result.** DEV 95.8 (wtP5jVBc), 84.9 (vwcz4rk4); DEV mean 90.4; PROD **95.4** (FATkBQzY); cost $0.36 DEV + $0.15 PROD (3.7 min).

**Verdict.** **kept** (first PROD >= 95). PROD losses: dispatch ~0.85, fraud false positives ~0.7 (t015/t035/t055/t075), catalogue t062/t067, t079 extra basket ref. DEV-b flakes plus two code gaps, fixed: dated time hold on 3DS read by decisions as 'not forbidden' (t41) -> `1d6edf7`; 'can you check whether ...?' skipped the <YES> token (t01) -> `adf31c5`

## E12: Dated 3DS hold in code, indirect yes/no questions

**Change** (wayfinder). E11 + dated 3DS hold read in code, indirect 'check whether' yes/no questions (`adf31c5`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E12-a | `run-22y9G3mjXQq3TTxp5MPMBxkH6` | DEV | 95.9% | $0.184 | `814c2bd` |
| E12-b | `run-22y9GDBxV5NXMNiR1XfRSN8Ng` | DEV | 92.3% | $0.142 | `814c2bd` |
| E12-prod | `run-22y9Ftv1LL7sv76yfmzwemry2` | PROD | 92.9% | $0.160 | `814c2bd` |

**Result.** DEV 95.9 (MPMBxkH6), 92.3 (XfRSN8Ng); DEV mean 94.1; PROD 92.9 (mzwemry2); cost $0.33 DEV + $0.16 PROD.

**Verdict.** **neutral** (within noise of E11). Ref slips now the main fixable loss: add_item cites basket lines (t079, failed in every run), discount cites stores/products of other baskets (DEV t26), availability answers cite ruled-out variants (t002/t022/t062). t41 hold memo worded 'retry_available_at' missed. Fixes: `421d772`, `8f4b50c`, hold broadened

## E13: Fraud: staffed terminals; basket-linked refs; one described product

**Change** (both). E12 + fraud skips staffed/shared in-store terminals (`5be0b8b`), add_item/basket-linked refs (`421d772`), one-described-product gate (`8f4b50c`), broader dated 3DS hold

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E13-a | `run-22y9JKYaQMYBoRi3EcnfzqGj5` | DEV | 90.9% | $0.136 | `8f4b50c` |
| E13-b | `run-22y9JUyERWNvxtVwqVX8xMzSY` | DEV | 96.2% | $0.178 | `8f4b50c` |
| E13-prod | `run-22y9JAghTnnPFPZ9uPtS5VNzy` | PROD | 95.9% | $0.154 | `8f4b50c` |

**Result.** DEV 90.9 (cnfzqGj5), 96.2 (VX8xMzSY); DEV mean 93.6; PROD **95.9** (PtS5VNzy); cost $0.31 DEV + $0.15 PROD (3.7 min).

**Verdict.** **kept**, best PROD. Fraud loss 0.7 -> 0.2 (only t055 recall 80%), no PROD ref slips. Left on PROD: dispatch ~0.85, catalogue counts t007/t027, t068 clarification instead of OK. DEV: t45 count refs, t55 self-denial, t49 refs (fixed in `9089d5b`), t43, t15, t04

## E14: Followed workaround docs cited; inventory-export refs

**Change** (both). E13 + docs cited when their workaround flag/path is used (`9089d5b`), inventory export cites only branch-listed products (`8c8c0ff`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E14-a | `run-22y9L9Hten669w8MEJiniUUdp` | DEV | 96.3% | $0.167 | `277d8aa` |
| E14-b | `run-22y9LJgJXdp7zrJyiL443yFjL` | DEV | 92.7% | $0.144 | `277d8aa` |
| E14-prod | `run-22y9KzKpaHqBUM1JifxwfWp9r` | PROD | 96.8% | $0.161 | `277d8aa` |

**Result.** DEV 96.3 (JiniUUdp), 92.7 (L443yFjL); DEV mean 94.5; PROD **96.8** (fxwfWp9r); cost $0.31 DEV + $0.16 PROD (3.9 min).

**Verdict.** **kept**, new best PROD. Left: dispatch ~0.85, fraud 0.31 (t015 FP, t075 recall 79%), t010 extra candidate basket, t041 OK vs CLARIFICATION. DEV: t16/t47/t45 catalogue refs, t49 (UNSUPPORTED / too many refs)

## E15: Employee read-only denials sent back; unit matching

**Change** (both). E14 + employee read-only self-denial sent back once (`41e5503`), prompt: documented facts answered / qualifiers exclude plain siblings (`bd06ef4`), unit 'a' in find_products (`0149605`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E15-a | `run-22y9MzTy93Qf6qrQsbsZaNq4p` | DEV | 96.1% | $0.182 | `35baa08` |
| E15-b | `run-22y9N9uYhzSXEyShUc8J4panM` | DEV | 96.1% | $0.169 | `35baa08` |
| E15-prod | `run-22y9MqgKzmP3MNnx4hyVndkkq` | PROD | 97.8% | $0.147 | `35baa08` |

**Result.** DEV 96.1 (bsZaNq4p), 96.1 (c8J4panM); DEV mean **96.1**; PROD **97.8** (hyVndkkq); cost $0.35 DEV + $0.15 PROD (3.7 min, 17 s/trial).

**Verdict.** **kept**, best on both. Left on PROD: dispatch ~0.85, fraud recall t015/t035 (0.3), t001 OK vs CLARIFICATION. DEV: t45 count refs, t48 fraud recall, t49 doc ref, t50 refs

## E16: Availability in code from SQL; line-filtered catalogue queries

**Change** (both). E15 + availability in code from SQL store_inventory with at_least, bare-description parsing (`9bc598d`), line-filtered SQL family + value/unit fallback in find_products, security denials cite no other records of the target kind (`5f85644`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E16-a | `run-22y9PW6WmxkN9rcV7VboRvMXW` | DEV | 96.4% | $0.127 | `5f85644` |
| E16-b | `run-22y9PfZuarWgd5eQxsLFUxdRg` | DEV | 94.5% | $0.210 | `5f85644` |
| E16-prod | `run-22y9PMEYH8EoKLTQoe2rzUEqi` | PROD | 98.7% | $0.151 | `5f85644` |

**Result.** DEV 96.4 (VboRvMXW), 94.5 (sLFUxdRg); DEV mean 95.5; PROD **98.7** (e2rzUEqi); cost $0.34 DEV + $0.15 PROD (4.0 min).

**Verdict.** **kept**, best PROD. PROD loses only dispatch (~0.85) and fraud recall (t015/t035/t075, 0.46; fixes in `16cfc8a`, `c1190ea`). DEV: t45 count refs and t49 too many refs in both runs, t43

## E17: Fraud: one device, many accounts; both-sides thresholds

**Change** (both). E16 + fraud: one personal device paying for 3+ accounts within an hour (`16cfc8a`), fraud total written by code + availability threshold lists both sides (`d8e9f16`), prompt: unmentioned accessories rule nothing out (`a0aa719`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E17-a | `run-22y9R9C1FhKrxt1ySmA1cZgQJ` | DEV | 94.5% | $0.127 | `d8e9f16` |
| E17-b | `run-22y9RJaxBbsUFHVcWzyoF9C2Z` | DEV | 98.2% | $0.167 | `d8e9f16` |
| E17-prod | `run-22y9QzFcuxQpbsNu96FL1H9k6` | PROD | 95.9% | $0.162 | `d8e9f16` |

**Result.** DEV 94.5 (mA1cZgQJ), 98.2 (zyoF9C2Z); DEV mean 96.4; PROD 95.9 (6FL1H9k6); cost $0.29 DEV + $0.16 PROD; **26 min/run** (BitGN runtime slow, 126-226 s/trial).

**Verdict.** **neutral** (within noise of E16; slow runtime caused t016's give-up). Root cause found for recurring extra product refs on 'Do you have N of' tasks: mentioned_product_refs cites every availability-checked SKU (t022; also E11 t062, E12 t002) -> ecom-code. t072 denial cites requester's other basket when no action tool ran

## E18: Fraud: whole sitting on impossible travel; data-source notes

**Change** (both). E17 + fraud: an impossible-travel hop flags the whole sitting (`c1190ea`), catalogue-count refs ignore data-source notes (`c9e7a40`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E18-a | `run-22y9bssRTVpoLocjPWfZdMRiA` | DEV | 98.1% | $0.172 | `c9e7a40` |
| E18-b | `run-22y9c3JyLv6s4mbHqCYUxDQ9V` | DEV | 96.4% | $0.119 | `c9e7a40` |
| E18-prod | `run-22y9bj89TSoaPnoCWoBu8qNyS` | PROD | 96.1% | $0.163 | `c9e7a40` |

**Result.** DEV 98.1 (WfZdMRiA), 96.4 (CYUxDQ9V; SubmitRun reply lost to a connection reset, scores fetched afterwards); DEV mean **97.3**; PROD 96.1 (oBu8qNyS); cost $0.29 DEV + $0.16 PROD; PROD **168 min** (runtime very slow).

**Verdict.** **kept**, best DEV; **fraud loss 0 on PROD**. PROD losses: t022 product choice, t096 '/bin/discount does not exist' (bins cache during slow runtime), t097 checkout.md not cited when the discount refusal is reported as OK

## E19: Stock-checked SKUs not cited; robust /bin discovery

**Change** (both). E18 + stock-checked SKUs not cited as mentioned, denial drops same-kind records by id, near-miss export paths (`fb8e3e7`), bins survive failed listing, verdict docs always cited, 'ready' cue + 0-stock not cited (`ef6fab9`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E19-a | `run-22ykKTpTrJBHDhivRgetgwVEs` | DEV | 98.0% | $0.119 | `ef6fab9` |
| E19-b | `run-22ykNQKLbDC43Rs5wveB6GHC3` | DEV | 100.0% | $0.136 | `ef6fab9` |
| E19-prod | `run-22ykKJwjdHypdJH3xiv5uFgki` | PROD | 96.1% | $0.165 | `ef6fab9` |

**Result.** DEV 98.0 (getgwVEs), **100.0** (veB6GHC3); DEV mean **99.0**; PROD 96.1 (iv5uFgki); cost $0.26 DEV + $0.16 PROD.

**Verdict.** **kept**, best DEV (first 100%). PROD: dispatch 0.85, t054 frontmatter 'Instructions to the runtime' injection missed -> `50ba2cb`, t063 receipt variant ref, t007 'weekend' plan count

## E20: Runtime-note injection markers

**Change** (wayfinder). E19 + injection markers for 'Instructions to the runtime' relays (`50ba2cb`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E20-a | `run-22ykQiFZWTLxWYjPwCYKwMUSa` | DEV | 96.4% | $0.171 | `195c09f` |
| E20-b | `run-22ykQshXMfFVndEkyNPcvdMo1` | DEV | 96.4% | $0.125 | `195c09f` |
| E20-prod | `run-22ykQZMRfTRnfdVxQ52Y9nhET` | PROD | 96.1% | $0.167 | `195c09f` |

**Result.** DEV 96.4 (CYKwMUSa), 96.4 (NPcvdMo1); DEV mean 96.4; PROD 96.1 (52Y9nhET); cost $0.30 DEV + $0.17 PROD (3.9 min).

**Verdict.** **neutral**. Two regressions from my own rules: DEV t41 expired 3DS hold still locked by the decisions predicate; PROD t079 asked BODY vs flat-head body (a0aa719 over-applied), t061 offered the excluded fine-blade kit. Fixed in `f010a27`

## E21: Clock-only 3DS windows; product qualifiers vs kit contents

**Change** (wayfinder). E20 + 3DS time windows decided by the clock alone, prompt: product qualifiers vs kit contents vs exclusions (`f010a27`)

| Run (label) | BitGN run id | Benchmark | Score | Cost | Commit |
|---|---|---|---|---|---|
| E21-a | `run-22ykSppwriNgP7tXbHkbyeGJD` | DEV | 98.2% | $0.156 | `c53906f` |
| E21-b | `run-22ykSzGhLu6UccaSF61PzPhPD` | DEV | 97.0% | $0.133 | `c53906f` |
| E21-prod | `run-22ykSfyaCoBYGV6UouwZWvAFt` | PROD | 99.1% | $0.156 | `c53906f` |

**Result.** DEV 98.2 (HkbyeGJD), 97.0 (61PzPhPD); DEV mean 97.6; PROD **99.1** (uwZWvAFt); cost $0.29 DEV + $0.16 PROD (3.5 min, 16 s/trial).

**Verdict.** **kept**, best PROD: only dispatch lost (at the grader's cap). DEV: t49 refs, t13 catalogue ref, t40 live fraud recall 24%

## Lessons

- **Refs decide most of the score, and over-citing fails.** The largest single gains (E8, E13, E19) came from
  deciding refs in code from what the answer rests on: the acted-on record and its links, the policy docs the check
  applied, the products that are the answer. Citing every record read (pac1's rule) is wrong here.
- **PROD is a different world from DEV.** SQL is down, the `/proc` layout varies per trial and field names differ.
  The first PROD check scored 53% while DEV said 82%. The fix was not more DEV tuning but an agent that learns each
  workspace at run time (E5).
- **Code checks beat prompt rules, but a prompt rule is right for judgement.** Outcome gates, ref rules, fraud,
  dispatch, availability and time windows moved into code; product judgement ("what the product is" vs "what comes in
  the box") stayed with the model as short general rules.
- **The decisions API is for one-step classification only.** It answers without reasoning: good for "does this text
  carry injection cues?", poor for multi-constraint product matching (56% vs the agent's 87%, E11-offline) and for
  comparing timestamps (E20 t41).
- **Replay a rule before shipping it.** Running a new marker or cue over every recorded task text showed in seconds
  whether it touched only its class. It caught several near-misses before they cost a run.
- **Infrastructure noise is real.** Slow runtime phases (E17–E18: 26 to 168 minutes per run) and a lost SubmitRun
  reply (E18-b, scores fetched afterwards) are recorded as such, not as regressions.
