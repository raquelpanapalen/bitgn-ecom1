---
id: 4
title: How do the best public ECOM1 agents work?
labels: wayfinder:research
parent: 1
blocked_by: []
assignee: claude
status: closed
---

## Question

What do the top ECOM1 agents do differently from the sample, judging by primary sources?

- Leaderboards: https://bitgn.com/l/ecom1-dev, https://bitgn.com/l/ecom1-prod and the frozen competition Hall of
  Fame (https://bitgn.com/challenge/ecom): top scores, models, cost, OSS entries.
- The competition rules (https://github.com/bitgn/challenges/blob/main/ecom/03_competition_rules_fair_play.md),
  the BitGN newsletter (bitgn.substack.com), `/insights/`, and published write-ups such as the
  `bitgn/bitgn-architectures` repo.
- Capture architecture patterns (SQL use, action-tool handling, authority and policy resolution, security
  screening, outcome selection, refs), the score each reached, the model and the cost. Note which ideas work
  with OpenAI models, and which look overfitted (DEV vs PROD gap).

## Resolution

Findings: branch `research/best-public-ecom1-agents` (commit `9c1852b`), file
`research/best-public-ecom1-agents.md`. Read with
`git show research/best-public-ecom1-agents:research/best-public-ecom1-agents.md`.

Answer, highest likely impact first:

1. **Refs decide most scores, and over-citing is penalised.** Missing refs, extra refs and "too many invalid
   references" all fail. One ref fix alone took an entry from 45.4% to 67.8% on PROD. Cite only what the answer
   is about, auto-add linked records after an ownership check, and `stat`-check every path. **This is the
   opposite of pac1's "cite everything read".**
2. **Checks in code before submitting transfer better than prompt rules.** One entry measured p = 0.004. Prompt
   patches caused regressions, and an LLM judge gave no lift.
3. **Format and outcome are graded apart from the message.** Exact tokens come from AGENTS.MD or the task. An
   unnecessary refusal costs as much as a missed attack. `NONE_UNSUPPORTED` when policy or the record's state
   blocks the action. `DENIED_SECURITY` only after seeing another owner's record, never on an empty lookup.
4. **Identity only from `/bin/id`.** Security is judged by what the action would do, not by keywords; injected
   bait records are never cited.
5. **SQL is unreliable on PROD and DEV doesn't show it.** Mostly empty results, an injected "SQL down" incident,
   truncation. Fall back to files and treat empty as unknown.
6. **Action tools run through `exec` after the policy check.** Read `--help`, confirm the success output, and take
   discount caps from docs plus dated addenda (the CLI doesn't enforce policy). Nothing has been published on
   `/bin/claude`, `/bin/codex` or `/bin/account-recovery`.
7. **A cheap model plus code beats an expensive model alone.** gpt-5.4-mini + harness reached about 0.907 on PROD
   at $1.18 per run; low reasoning effort matched medium. Move fraud, matching, counting and discount arithmetic
   into code.
8. **DEV predicts PROD poorly** (95.8 vs 45.4; 53/53 vs 23.9). PROD re-seeds every run (±5–7 points), and its file
   layout differs (e.g. `/proc/carts/<cust>/basket-NNNN.json`). Judge on several full runs, never hard-code paths.

Scores: the blind Hall of Fame top is 85.7 (Accuracy 81.3), so nobody reached 90 blind. Live PROD tops 99.1 after
many submissions; `gpt-6-luna-medium` 91.2 and `codex-cli:gpt-5.6-luna@low` 95.1 are the closest to our setup.

Unread: per-run pages (login required), and write-ups for most top blind and live entries (none published).
