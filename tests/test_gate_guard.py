"""Confirmation word check (9.4), sentence guard (10.3) and language detection (5.3)."""
import pytest

from agent.guards import check_sentence
from agent.i18n import asks_for_english, is_full_english_sentence, yes_check

ALLOWED = {176, 220, 84, 105, 2640, 1920, 4560}


@pytest.mark.parametrize("text,ok", [
    ("हाँ, confirm कर दो", True), ("OK, confirm", True), ("haan theek hai", True), ("ji kar do", True),
    ("No problem, confirm karo", True), ("koi baat nahi, bhej do", True), ("Haan bas, aur kuch nahi", True),
    ("haan, 15 wala theek hai", True), ("ओके", True),
    ("nahi ruko haan theek hai confirm", False), ("haan par mat bhejo", False), ("ruko", False), ("hmm", False),
    ("नहीं", False),
])
def test_yes_check_hindi(text, ok):
    assert yes_check(text, "hi") is ok


def test_yes_check_english_and_tamil():
    assert yes_check("Yes, go ahead", "en") is True
    assert yes_check("No, wait", "en") is False
    assert yes_check("சரி", "ta") is None          # Tamil: LLM flag only until native review


@pytest.mark.parametrize("s,rule", [
    ("Main aapko 10% off de deti hoon.", "discount"), ("Is pe scheme hai.", "discount"), ("डिस्काउंट मिलेगा", "discount"),
    ("Livon 79 रुपये का है।", "price"), ("Total ₹4,999 hai.", "price"),
    ("5 baje free honge.", None), ("6 piece offer karti hoon.", None), ("Parachute 176 रुपये का है।", None),
    ("Kul 4,560 rupaye.", None),
])
def test_guard(s, rule):
    assert check_sentence(s, ALLOWED, "hi")[1] == rule


def test_language_detection():
    assert asks_for_english("Can you speak in English please?")
    assert asks_for_english("English mein baat karo")
    assert is_full_english_sentence("Please send seven pieces of it.")
    assert not is_full_english_sentence("Parachute 500 ml 10 bhej do")
    assert not is_full_english_sentence("haan theek hai")


def test_plain_answer_is_strict():
    from agent.i18n import plain_answer
    yes = ["Haan ji.", "Haan ji, boliye.", "Haan bhej do.", "Haan, theek hai.", "haan theek hai confirm",
           "No problem, confirm karo.", "हाँ, confirm कर दो", "Ji", "Yes please, send it"]
    no = ["Nahi.", "Nahi, abhi nahi.", "Abhi rehne do.", "Nahi, bas itna hi.", "Nahi ji"]
    llm = ["Bas.", "Haan, par 10.", "Nihar abhi rehne do.", "Bas 3 bache hain.", "Theek hai, phir kuch nahi.",
           "Haan nahi", "Parachute 500 ml 10."]
    assert [plain_answer(t) for t in yes] == [True] * len(yes)
    assert [plain_answer(t) for t in no] == [False] * len(no)
    assert [plain_answer(t) for t in llm] == [None] * len(llm)


def test_retailer_words_in_either_script():
    from agent.tools import STOCK_OUT, said_total, spoken_numbers
    assert spoken_numbers("पैराशूट 500 मिलीलीटर खत्म हो रहा है") == set()          # pack size is not a quantity
    assert STOCK_OUT.search("पैराशूट 500 मिलीलीटर खत्म हो रहा है")
    assert 10 not in spoken_numbers("Nihar 500 ml 10 box bhej do")                   # box count is not pieces
    assert 10 not in spoken_numbers("निहार के दस बॉक्स भेज दो")
    assert spoken_numbers("Ek box mein 12, to 24") >= {12, 24}
    assert said_total("Parachute 500 wala 15 kar do", 15) and said_total("कुल 15", 15)
    assert not said_total("15 aur bhejo", 15)


def test_danda_ends_a_word():
    # STT ends Hindi sentences with "।" (U+0964, inside the Devanagari block): it must not glue onto the last word.
    from agent.i18n import digits_for_llm, says_done, yes_check
    assert yes_check("हाँ।", "hi") is True
    assert yes_check("हाँ जी, कन्फर्म कर दो।", "hi") is True
    assert yes_check("नहीं।", "hi") is False
    assert says_done("बस।")
    assert digits_for_llm("Jasmine वाली, चौबीस।") == "Jasmine वाली, 24।"


def test_unsold_stock_and_future_claims():
    from agent.call import ACTION_CLAIM
    from agent.tools import STOCK_FULL
    from engine.qty_parser import parse
    assert parse("have plenty").kind == "have_plenty" and parse("not sold").kind == "have_plenty"
    assert STOCK_FULL.search("सभी बचे हुए हैं, नहीं बिके हैं।") and STOCK_FULL.search("sab bache hain")
    assert not STOCK_FULL.search("3 bache hain")
    assert ACTION_CLAIM.search("ठीक है। Parachute 500 ml को हटा देती हूँ।")   # seen in a real call, no tool ran
    assert not ACTION_CLAIM.search("Parachute 500 ml के 8 भेज दूँ?")
