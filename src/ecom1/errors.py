"""Errors shared by every agent and the harness."""


class OutOfCredits(BaseException):
    """The model account has no credits: every further call fails, so the whole run must stop unsubmitted.

    A BaseException on purpose: the harness catches Exception per trial and would carry on, scoring 0 everywhere.
    """


def is_out_of_credits(exc: BaseException) -> bool:
    """An OpenAI 429 for exhausted credits/quota (not an ordinary rate limit, which is worth retrying)."""
    code = getattr(exc, "code", None)  # openai.APIStatusError carries the error body's code
    text = repr(exc).lower()
    return code == "insufficient_quota" or "insufficient_quota" in text or "no credits remaining" in text
