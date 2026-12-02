"""Limits and model settings for one trial of the baseline (sample) loops."""

MAX_STEPS = 30                 # model requests per trial (sample default)
MAX_OUTPUT_TOKENS = 8192       # per reply, reasoning included (pac1: luna runs away without a cap)
REQUEST_TIMEOUT_S = 90         # per model request
EFFORTS = ["high", "medium", "low", "none"]
DEFAULT_MODEL = "gpt-6-luna"   # pac1's agent model; the ECOM sample defaults to gpt-4.1-2025-04-14
DEFAULT_EFFORT = "medium"
