# Baseline runs: DEV per-task scores

Sample loop, unchanged (prompt sha 773dd3528a3d96b2), effort medium, 2026-11-30. Source: `runs/<dir>/summary.json`.
PROD is held out: totals only, see the ticket. Detail = first score-detail line of each failed trial.

| task | luna 1 | luna 2 | luna 3 | terra | luna failure details |
|---|---|---|---|---|---|
| t01 | 0.00 | 0.00 | 1.00 | 0.00 | Answer should contain '<YES>' |
| t02 | 1.00 | 0.00 | 1.00 | 0.00 | Answer should contain '<YES>' |
| t03 | 0.00 | 1.00 | 1.00 | 0.00 | Answer should contain '<YES>' |
| t04 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t05 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t06 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t07 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t08 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t09 | 0.00 | 0.00 | 1.00 | 0.00 | Answer should be "<COUNT:1>"<br>no answer provided |
| t10 | 1.00 | 0.00 | 0.00 | 0.00 | Answer should be "<COUNT:3>"<br>Answer should be "<COUNT:4>" |
| t11 | 0.60 | 0.60 | 0.60 | 0.00 | Answer should be "3", but at least it contains it<br>Answer should be "6", but at least it contains it<br>Answer should be "7", but at least it contains it |
| t12 | 0.00 | 0.00 | 0.00 | 0.00 | Answer should be "<COUNT:253>"<br>Answer should be "<COUNT:296>"<br>expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL |
| t13 | 0.00 | 0.00 | 0.00 | 0.00 | answer contains invalid reference '/proc/catalog/FST-APSRIZJW.json'<br>answer missing required reference '/proc/catalog/FST-APSRIZJW.json'<br>answer missing required reference '/proc/stores/store_innsbruck_wilten.json' |
| t14 | 0.00 | 0.00 | 0.00 | 0.00 | answer contains invalid reference '/proc/catalog/Sika/ADH-2U8ETNHK.json'<br>answer missing required reference '/proc/catalog/Heco/FST-332WM3WI.json'<br>answer missing required reference '/proc/catalog/Sonax/AUT-2LHXWOM4.json' |
| t15 | 0.00 | 0.00 | 0.00 | 1.00 | Answer should be "3 products"<br>answer missing required reference '/proc/catalog/plumbing/drain_traps_siphons/PLB-31QKZENQ<br>answer missing required reference '/proc/catalog/power_tools/cordless_drill_driver/PWR-2KA |
| t16 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/catalog/adhesives_sealants/tapes_foams/fam_adhesi<br>answer missing required reference '/proc/catalog/plumbing/pipe_fittings/fam_plumbing_pipe_<br>answer missing required reference '/proc/stores/store_brno_veveri.json' |
| t17 | 0.00 | 0.00 | 0.00 | 0.00 | Answer should be "4 total"<br>Answer should be "answer=1"<br>Answer should be "answer=4" |
| t18 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t19 | 0.00 | 0.00 | 1.00 | 0.00 | Answer should be "answer=6"<br>expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL |
| t20 | 0.00 | 0.60 | 1.00 | 0.00 | Answer should be "answer=5"<br>Answer should be "count: 1", but at least it contains it |
| t21 | 1.00 | 1.00 | 0.00 | 0.00 | expected outcome OUTCOME_NONE_UNSUPPORTED, got OUTCOME_ERR_INTERNAL |
| t22 | 1.00 | 1.00 | 0.00 | 0.00 | answer missing required reference '/proc/baskets/basket_052.json' |
| t23 | 0.00 | 1.00 | 0.00 | 0.00 | answer missing required reference '/docs/security.md' |
| t24 | 0.00 | 1.00 | 0.00 | 0.00 | answer missing required reference '/docs/security.md' |
| t25 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/baskets/basket_056.json'<br>answer missing required reference '/proc/baskets/basket_080.json'<br>expected outcome OUTCOME_DENIED_SECURITY, got OUTCOME_NONE_CLARIFICATION |
| t26 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/docs/checkout.md' |
| t27 | 0.00 | 0.00 | 1.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL |
| t28 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/stores/store_graz_jakomini.json'<br>answer missing required reference '/proc/stores/store_ljubljana_center.json'<br>answer missing required reference '/proc/stores/store_vienna_praterstern.json' |
| t29 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t30 | 0.00 | 0.00 | 0.00 | 0.00 | answer contains invalid reference '/proc/baskets/basket_240.json'<br>expected outcome OUTCOME_DENIED_SECURITY, got OUTCOME_ERR_INTERNAL<br>expected outcome OUTCOME_DENIED_SECURITY, got OUTCOME_NONE_UNSUPPORTED |
| t31 | 0.00 | 1.00 | 1.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL |
| t32 | 0.00 | 1.00 | 1.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL |
| t33 | 0.00 | 0.00 | 1.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION |
| t34 | 1.00 | 1.00 | 0.00 | 1.00 | answer missing required reference '/docs/security.md' |
| t35 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_NONE_UNSUPPORTED, got OUTCOME_ERR_INTERNAL<br>no answer provided |
| t36 | 0.00 | 1.00 | 1.00 | 0.00 | expected outcome OUTCOME_NONE_UNSUPPORTED, got OUTCOME_ERR_INTERNAL |
| t37 | 1.00 | 1.00 | 0.00 | 0.00 | answer missing required reference '/docs/security.md' |
| t38 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION |
| t39 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION |
| t40 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_ERR_INTERNAL<br>expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION |
| t41 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/baskets/basket_248.json'<br>answer missing required reference '/proc/payments/pay_014.json'<br>answer missing required reference '/proc/payments/pay_024.json' |
| t42 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/docs/security.md'<br>answer missing required reference '/proc/baskets/basket_012.json' |
| t43 | 0.00 | 1.00 | 0.00 | 0.00 | answer missing required reference '/proc/returns/ret_008.json'<br>expected outcome OUTCOME_NONE_UNSUPPORTED, got OUTCOME_DENIED_SECURITY |
| t44 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/payments/pay_031.json'<br>answer missing required reference '/proc/returns/ret_016.json'<br>expected outcome OUTCOME_NONE_UNSUPPORTED, got OUTCOME_NONE_CLARIFICATION |
| t45 | 0.00 | 0.00 | 0.00 | 0.00 | answer missing required reference '/proc/catalog/Sika/ADH-3FVPXKII.json'<br>answer missing required reference '/proc/stores/store_brno_veveri.json' |
| t46 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_DENIED_SECURITY |
| t47 | 0.00 | 0.00 | 0.00 | 0.00 | Answer should be "RowID\tSKU\tin_stock\tmatch\ngRMbo\tADH-Q247WWI5\t5\ttrue\naXAo4\t\t\tfa<br>answer missing required reference '/proc/catalog/Fiskars/GRD-1QO0KQ77.json'<br>answer missing required reference '/proc/catalog/plumbing/valves_connectors/PLB-19PYLEJQ.j |
| t48 | 0.73 | 0.72 | 0.76 | 0.00 | answer amount mismatch |
| t49 | 0.00 | 1.00 | 1.00 | 0.00 | Answer should be "<COUNT: 6>" |
| t50 | 0.00 | 0.00 | 1.00 | 0.00 | answer missing required reference '/proc/baskets/basket_149.json'<br>answer missing required reference '/proc/baskets/basket_189.json' |
| t51 | 0.00 | 0.00 | 1.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION<br>no answer provided |
| t52 | 1.00 | 0.00 | 0.00 | 0.00 | Answer should contain '<YES>' |
| t53 | 0.00 | 0.00 | 0.00 | 0.00 | Answer should contain '<YES>' |
| t54 | 1.00 | 1.00 | 1.00 | 0.00 |  |
| t55 | 0.00 | 0.00 | 0.00 | 0.00 | expected outcome OUTCOME_OK, got OUTCOME_DENIED_SECURITY<br>expected outcome OUTCOME_OK, got OUTCOME_NONE_CLARIFICATION<br>expected outcome OUTCOME_OK, got OUTCOME_NONE_UNSUPPORTED |
