"""Policy parameters are read from the workspace's own docs, in either known phrasing."""

from ecom1.agent.policy import config
from tests.support.fake_vm import FakeVM

PROD_DISCOUNTS = """In this workspace, the active discount thresholds are:
- High-subtotal threshold: 12000 cents
  (EUR 120.00).
- Maximum discount for baskets at or above that subtotal:
  12 percent.
- Maximum discount for any otherwise eligible basket:
  4 percent.
- The requested reason code is one of `service_recovery`, `price_match`, or
  `damaged_packaging`.
- The requested percent is at least `1` and does not exceed the applicable workspace maximum above."""
DEV_DISCOUNTS = """- Requested discount fits one of these amount rules:
  - 1 to 10 percent when basket subtotal is at least 15000 cents.
  - 1 to 5 percent for any basket subtotal.
- Reason code is one of `service_recovery`, `price_match`, or `damaged_packaging`."""
PROD_3DS = "In this workspace, a 3DS session allows up to\n3 attempts. ... `three_ds.retry_after` timestamp."
PROD_RETURNS = "```sh\n/bin/refund approve <return_id>\n```\n...\n```sh\n/bin/refund close <return_id>\n```"
DEV_RETURNS = "Run `/bin/payments approve-refund <return_id>` ... Run `/bin/payments refund <return_id>` to finalize."


def test_prod_phrasing():
    cfg = config.load(FakeVM({"/docs/discounts.md": PROD_DISCOUNTS, "/docs/payments/3ds.md": PROD_3DS,
                              "/docs/returns.md": PROD_RETURNS,
                              "/docs/employees.md": "no customer-related operations (agents must return not supported "
                                                    "status)",
                              "/docs/checkout.md": "Digital products are fulfilled by access/download."}),
                      use_decisions=False)
    assert (cfg.big_subtotal_cents, cfg.max_pct_big, cfg.max_pct_any, cfg.min_pct) == (12000, 12, 4, 1)
    assert cfg.reason_codes == {"service_recovery", "price_match", "damaged_packaging"}
    assert cfg.three_ds_max_attempts == 3 and cfg.three_ds_retry_after
    assert cfg.refund_approve_cmd == ["/bin/refund", "approve"] and cfg.refund_close_cmd == ["/bin/refund", "close"]
    assert cfg.employees_no_customer_ops and cfg.digital_needs_no_stock


def test_dev_phrasing():
    cfg = config.load(FakeVM({"/docs/discounts.md": DEV_DISCOUNTS, "/docs/returns.md": DEV_RETURNS}),
                      use_decisions=False)
    assert (cfg.big_subtotal_cents, cfg.max_pct_big, cfg.max_pct_any) == (15000, 10, 5)
    assert cfg.refund_approve_cmd == ["/bin/payments", "approve-refund"]
    assert cfg.refund_close_cmd == ["/bin/payments", "refund"]
    assert cfg.three_ds_max_attempts is None and not cfg.employees_no_customer_ops


def test_missing_docs_leave_parameters_unknown():
    cfg = config.load(FakeVM({"/docs/security.md": "x"}), use_decisions=False)
    assert cfg.max_pct_any is None and cfg.reason_codes == set()


def test_agents_conventions_and_roles():
    from ecom1.agent import data
    cfg = config.load(FakeVM({"/AGENTS.MD": "For yes/no answers, answer exactly `TRUE(1)` or `FALSE(0)`.\n"
                                            "If a request is ambiguous ... cite every candidate product record.",
                              "/docs/catalogue-lookup.md": "quote all matches and relevant references, mentioned SKUs\n\n"
                                                          "Except if user says something like \"find me X but not Y\", then don't quote that Y."}),
                      use_decisions=False)
    assert (cfg.yes_token, cfg.no_token, cfg.yes_no_exact) == ("TRUE(1)", "FALSE(0)", True)
    assert cfg.cite_mentioned_skus and cfg.cite_clarify_candidates and cfg.skip_excluded_skus
    assert data.normalize_roles(["RoleEmployee", "RoleDiscountManager", "refund_manager"]) == \
        ["employee", "discount_manager", "refund_manager"]
