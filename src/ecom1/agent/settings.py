"""Limits and model settings for one trial of the main agent."""

DEFAULT_MODEL = "gpt-6-luna"
DEFAULT_EFFORT = "medium"
MAX_OUTPUT_TOKENS = 8192       # per reply, reasoning included (luna runs away without a cap)
REQUEST_TIMEOUT_S = 90         # per model request

MAX_STEPS = 30                 # model requests per trial
WARN_STEPS_LEFT = 5            # warn the model this many steps before the limit
TRIAL_BUDGET_S = 300           # wall clock per trial (E5 mean ~20 s); past it the trial reports what it has
WARN_BUDGET_SHARE = 0.75       # warn the model once this share of the budget is used
EFFORTS = ["high", "medium", "low", "none"]  # reasoning effort ladder; lowered after a capped reply
SHOW_MATCHES = 50              # search/find results shown before an explicit truncation marker
MAX_ERR_INTERNAL_REJECTS = 2   # times an unjustified OUTCOME_ERR_INTERNAL is sent back
