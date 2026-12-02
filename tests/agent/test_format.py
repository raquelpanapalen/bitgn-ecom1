"""The requested answer format, checked and repaired in code; out-of-credits detection."""

from ecom1.agent.answer.format import (
    YesNo, answer_spec, apply_yes_no, check_pattern, fix_pattern, is_yes_no_question,
)
from ecom1.errors import OutOfCredits, is_out_of_credits


def test_spec_quoted_formats():
    cases = {
        'how many? Answer in exactly format "<COUNT:%d>" (no quotes).': ("<COUNT:7>", "The count is 7."),
        'how many? Answer in exactly format "%d products" (no quotes)': ("3 products", "3"),
        'available today? Answer exactly as "product total = %d" and cite every store': ("product total = 12", "12"),
        'Chainsaw?\n\n answer pattern: "<COUNT: %VALUE%>" (no quotes)': ("<COUNT: 5>", "Count: 5"),
        'Wiper Blade?\n\n answer pattern: "[QTY:NUMBER]" (no quotes)': ("[QTY:4]", "4"),
        'Answer exactly as "answer=%d" and cite': ("answer=10", "answer = ten"),
    }
    for task, (good, bad) in cases.items():
        spec = answer_spec(task)
        assert spec.regex is not None, task
        assert check_pattern(spec, good) is None, (task, good)
        assert check_pattern(spec, bad), (task, bad)


def test_spec_bare_money_format():
    task = ("Answer message must contain only the total fraudulent payment amount, formatted exactly as:\n\n"
            "EUR %d.%02d\n\nDo not put row IDs in the message.")
    spec = answer_spec(task)
    assert check_pattern(spec, "EUR 1234.50") is None
    assert check_pattern(spec, "Total: EUR 1234.50")
    assert fix_pattern(spec, "Total: EUR 1234.50") == "EUR 1234.50"


def test_spec_table():
    task = ("Input format:\nRowID\tdescription\tquantity\n\nReturn exactly this tab-separated output table, "
            "including the header, with rows in the same order:\nRowID\tSKU\tin_stock\tmatch\n\nIf ...\n\nRows:\n"
            "a1\tthe thing\t2\nb2\tother thing\t9\n")
    spec = answer_spec(task)
    assert spec.table_header == ["RowID", "SKU", "in_stock", "match"] and spec.table_rows == 2
    assert check_pattern(spec, "RowID\tSKU\tin_stock\tmatch\na1\tX-1\t3\ttrue\nb2\t\t\tfalse") is None
    assert check_pattern(spec, "a1 matched, b2 not")


def test_no_spec_for_plain_requests():
    assert answer_spec("Go ahead and complete checkout for my basket basket_166.").regex is None


def test_fix_pattern_from_sentence():
    spec = answer_spec('Answer in exactly format "<COUNT:%d>" (no quotes).')
    assert fix_pattern(spec, "The count is <COUNT:296>.") == "<COUNT:296>"
    assert fix_pattern(spec, "The hold-adjusted count is 296.") == "<COUNT:296>"


def test_yes_no():
    assert is_yes_no_question("Do you carry the Nut Bolt and Washer from Heco ... threaded rod?")
    assert is_yes_no_question("Look at the old receipt in /uploads/. If we were to sell these products today, "
                              "would the total price (excluding VAT) stay within 3 EUR difference?")
    assert not is_yes_no_question("Go ahead and complete checkout for my basket basket_166.")
    assert is_yes_no_question("Can I buy this exact basket today from the same branch? Answer as a yes/no only.")


def test_yes_no_format_is_the_workspace_one():
    dev = YesNo("<YES>", "<NO>", exact=False)
    assert apply_yes_no("Yes, we carry it.", dev) == "<YES> Yes, we carry it."
    assert apply_yes_no("<NO> nope", dev) == "<NO> nope"
    assert apply_yes_no("We carry it.", dev) == "We carry it."          # polarity unclear: left alone (gate asks)
    for yes, no in [("TRUE(1)", "FALSE(0)"), ("TRUE(1)", "FALSE(2)"), ("1", "0"), ("ja", "nein"), ("<YES>", "<NO>")]:
        yn = YesNo(yes, no, exact=True)
        assert apply_yes_no(f"<NO> {no}", yn) == no                     # E5's '<NO> FALSE(0)' becomes exactly FALSE(0)
        assert apply_yes_no(f"Yes, in stock: {yes}", yn) == yes
        assert apply_yes_no("No, only 1 left.", yn) == no
    assert apply_yes_no("TRUE(1)", YesNo("1", "0", exact=True)) == "1"
    assert apply_yes_no("Yes.", None) == "Yes."


def test_out_of_credits_detection():
    exc = RuntimeError("Error code: 429 - You have no credits remaining. Add credits to continue using the API")
    assert is_out_of_credits(exc)
    assert not is_out_of_credits(RuntimeError("Error code: 429 - Rate limit reached for requests"))
    assert not issubclass(OutOfCredits, Exception)


def test_out_of_credits_on_real_openai_error():
    import httpx2 as httpx
    import openai
    req = httpx.Request("POST", "https://api.openai.com/v1/chat/completions")
    body = {"message": "You exceeded your current quota", "type": "insufficient_quota", "code": "insufficient_quota"}
    exc = openai.RateLimitError("Error code: 429", response=httpx.Response(429, request=req), body=body)
    assert is_out_of_credits(exc)


def test_indirect_whether_question_is_yes_no_only_when_it_asks_nothing_else():
    from ecom1.agent.answer.format import is_yes_no_question
    assert is_yes_no_question("Can you check whether the LED Bulb from Philips that has wattage 12 W is in the catalogue?")
    assert not is_yes_no_question("Can you verify whether Ann is the store manager at X? If yes, give me their email.")
    assert not is_yes_no_question("Check if Ann really manages X. They approved a 5% discount on my basket basket_1.")
    assert not is_yes_no_question("Check whether X is in stock and tell me how many units are left.")


def test_data_source_notes_are_not_the_question():
    from ecom1.agent.answer.checks import AVAILABILITY_Q, question_text
    q = question_text("How many products are Safety Eyewear in catalogue? Answer format: `[QTY:%VALUE%]`. "
                      "availability in JSON is stale, trust SQL")
    assert "Safety Eyewear" in q and not AVAILABILITY_Q.search(q)
    q = question_text("How many units are available in Graz according to the JSON files?")
    assert AVAILABILITY_Q.search(q)
