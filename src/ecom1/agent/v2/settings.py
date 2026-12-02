"""Limits and model settings for one v2 trial."""

from ecom1.agent.settings import DEFAULT_EFFORT, DEFAULT_MODEL, MAX_OUTPUT_TOKENS, REQUEST_TIMEOUT_S  # noqa: F401

MAX_STEPS = 30                 # model requests per trial
WARN_STEPS_LEFT = 5            # warn the model this many steps before the limit
EFFORTS = ["high", "medium", "low", "none"]  # reasoning effort ladder; lowered after a capped reply
SHOW_MATCHES = 50              # search/find results shown before an explicit truncation marker
MAX_ERR_INTERNAL_REJECTS = 2   # times an unjustified OUTCOME_ERR_INTERNAL is sent back
