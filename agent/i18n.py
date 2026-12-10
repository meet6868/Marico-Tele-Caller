"""Word lists for the confirmation gate (9.4) and language switching (5.3)."""
from __future__ import annotations

import re

HARMLESS = ["koi baat nahi", "koi baat nahin", "koi dikkat nahi", "koi dikkat nahin", "no problem", "aur kuch nahi",
            "aur kuch nahin", "nothing else", "कोई बात नहीं", "कोई दिक्कत नहीं", "नो प्रॉब्लम", "और कुछ नहीं"]

YES = {
    "hi": ["हाँ", "हां", "जी", "ठीक है", "कर दो", "कर दीजिए", "भेज दो", "भेज दीजिए", "कन्फर्म", "ओके",
           "haan", "han", "haa", "ji", "jee", "theek hai", "thik hai", "kar do", "kar dijiye", "bhej do", "bhej dijiye"],
    "en": ["yes", "yeah", "yep", "ok", "okay", "confirm", "confirmed", "go ahead", "sure", "done", "fine"],
    "ta": ["ஆமா", "ஆமாம்", "சரி", "ஓகே"],
}
NO = {
    "hi": ["नहीं", "नही", "मत", "रुको", "रुकिए", "nahi", "nahin", "nai", "mat", "ruko", "rukiye"],
    "en": ["no", "not", "wait", "don't", "dont", "stop", "cancel", "hold"],
    "ta": ["இல்லை", "வேண்டாம்"],
}


def _has(text: str, phrase: str) -> bool:
    # Whole-word match that also works for Devanagari (\b is unreliable around combining marks).
    return re.search(rf"(?<![\wऀ-ॣ०-ॿ]){re.escape(phrase)}(?![\wऀ-ॣ०-ॿ])", text) is not None


def yes_check(text: str, lang: str) -> bool | None:
    """True = clear yes, False = not a clear yes. None = no word list for this language (use the LLM flag only)."""
    if lang == "ta":
        return None
    t = " " + text.lower() + " "
    for h in HARMLESS:
        t = t.replace(h, " ")
    langs = ["hi", "en"] if lang == "hi" else ["en"]
    yes = any(_has(t, w) for l in langs for w in YES[l])
    no = any(_has(t, w) for l in langs for w in NO[l])
    return yes and not no


# Plain yes / plain no to the pending offer (or to "is this <shop>?") is answered by code, without the LLM.
# Every word must be in one of these sets; anything else ("haan, par 10", "Nihar rehne do") goes to the LLM.
PLAIN_YES = {"haan", "han", "haa", "ha", "haanji", "hanji", "theek", "thik", "chalega", "bhej", "bhejo", "confirm",
             "boliye", "bolo", "bataiye", "sahi", "yes", "yeah", "yep", "ok", "okay", "sure", "fine", "done", "send",
             "हाँ", "हां", "ठीक", "चलेगा", "भेज", "भेजो", "कन्फर्म", "बोलिए", "बोलो", "बताइए", "सही", "ओके"}
PLAIN_NO = {"nahi", "nahin", "nai", "na", "mat", "rehne", "no", "nope", "नहीं", "नही", "मत", "रहने", "ना"}
NEUTRAL = {"ji", "jee", "hai", "do", "dijiye", "kar", "karo", "kijiye", "bas", "abhi", "itna", "itnaa", "hi", "please",
           "go", "ahead", "it", "thanks", "जी", "है", "दो", "दीजिए", "कर", "करो", "बस", "अभी", "इतना", "ही"}


def plain_answer(text: str) -> bool | None:
    """True = plain yes, False = plain no, None = anything else (the LLM decides)."""
    t = " " + text.lower() + " "
    for h in HARMLESS:
        t = t.replace(h, " ")
    words = re.findall(r"[^\s,.!?।]+", t)
    if not words or len(words) > 6 or any(w not in PLAIN_YES | PLAIN_NO | NEUTRAL for w in words):
        return None
    yes, no = any(w in PLAIN_YES for w in words), any(w in PLAIN_NO for w in words)
    if yes != no:
        return yes
    return True if not no and words[0] in ("ji", "jee", "जी") else None      # "ji" alone = yes


# "That's all": a decline of an item offer with one of these goes straight to the read-back.
DONE = ["bas", "itna hi", "itnaa hi", "aur kuch nahi", "aur kuch nahin", "that's all", "that is all", "nothing else",
        "बस", "इतना ही", "और कुछ नहीं"]


# Number words a retailer may say. STT writes them in either script ("Das", "दस", "चौबीस").
_DEVANAGARI_1_100 = ("एक दो तीन चार पाँच छह सात आठ नौ दस ग्यारह बारह तेरह चौदह पंद्रह सोलह सत्रह अठारह उन्नीस बीस इक्कीस बाईस तेईस चौबीस पच्चीस छब्बीस सत्ताईस अट्ठाईस उनतीस तीस इकतीस बत्तीस तैंतीस चौंतीस पैंतीस छत्तीस सैंतीस अड़तीस उनतालीस चालीस इकतालीस बयालीस तैंतालीस चवालीस पैंतालीस छियालीस सैंतालीस अड़तालीस उनचास पचास"
                     " इक्यावन बावन तिरपन चौवन पचपन छप्पन सत्तावन अट्ठावन उनसठ साठ इकसठ बासठ तिरसठ चौंसठ पैंसठ छियासठ सड़सठ अड़सठ उनहत्तर सत्तर इकहत्तर बहत्तर तिहत्तर चौहत्तर पचहत्तर छिहत्तर सतहत्तर अठहत्तर उनासी अस्सी इक्यासी बयासी तिरासी चौरासी पचासी छियासी सत्तासी अट्ठासी नवासी नब्बे इक्यानवे बानवे तिरानवे चौरानवे पचानवे छियानवे सत्तानवे अट्ठानवे निन्यानवे सौ").split()
NUMBER_WORDS = {w: i for i, w in enumerate(_DEVANAGARI_1_100, 1)}
NUMBER_WORDS.update({"पांच": 5, "छः": 6, "छे": 6, "पन्द्रह": 15, "बाइस": 22, "तेइस": 23})
NUMBER_WORDS.update({
    "ek": 1, "do": 2, "teen": 3, "tin": 3, "char": 4, "chaar": 4, "paanch": 5, "panch": 5, "chhe": 6, "chhah": 6,
    "che": 6, "saat": 7, "aath": 8, "nau": 9, "das": 10, "gyarah": 11, "gyara": 11, "barah": 12, "baarah": 12,
    "bara": 12, "terah": 13, "chaudah": 14, "pandrah": 15, "solah": 16, "satrah": 17, "atharah": 18, "unnis": 19,
    "bees": 20, "bis": 20, "ikkis": 21, "bais": 22, "teis": 23, "chaubis": 24, "chobis": 24, "pachis": 25,
    "pachees": 25, "pachchis": 25, "chhabbis": 26, "sattais": 27, "atthais": 28, "tees": 30, "paintis": 35,
    "chalis": 40, "chaalis": 40, "paintalis": 45, "pachas": 50, "pachaas": 50, "saath": 60, "sattar": 70,
    "assi": 80, "nabbe": 90, "sau": 100})
AMBIGUOUS_NUMBER_WORDS = {"do", "दो", "ek", "एक", "saath", "bis", "tin", "che"}   # also "give", "a", "with"...


def digits_for_llm(text: str) -> str:
    """'Parashut 500 mL Das bhej do' -> 'Parashut 500 mL 10 bhej do': the LLM misreads number words in Latin script."""
    def sub(m):
        w = m.group(0)
        n = NUMBER_WORDS.get(w.lower())
        return str(n) if n is not None and w.lower() not in AMBIGUOUS_NUMBER_WORDS else w
    return re.sub(r"(?<![\wऀ-ॣ०-ॿ])[\wऀ-ॣ०-ॿ]+(?![\wऀ-ॣ०-ॿ])", sub, text)


def says_done(text: str) -> bool:
    t = " " + text.lower() + " "
    return any(_has(t, w) for w in DONE)


ENGLISH_FUNCTION_WORDS = {"i", "you", "we", "the", "is", "are", "am", "want", "please", "send", "can", "will", "my",
                          "your", "this", "that", "it", "do", "does", "have", "need", "what", "how", "much", "many",
                          "and", "to", "for", "of", "in", "me", "give", "would", "like", "speak", "talk"}
HINDI_ROMAN_WORDS = {"hai", "hain", "kar", "karo", "do", "bhej", "bhejo", "nahi", "haan", "ka", "ki", "ke", "ko",
                     "mein", "aur", "kya", "kitna", "kitne", "bhi", "abhi", "wala", "wali", "theek", "ji", "dijiye",
                     "chahiye", "hoga", "tha", "the", "bas", "acha", "achha"}
SWITCH_TO_ENGLISH = re.compile(r"(english (me|mein|main|mai)|in english|speak english|talk in english|english please|"
                               r"angrezi|अंग्रेज़ी|अंग्रेजी|इंग्लिश में|english में)", re.I)


def is_full_english_sentence(text: str) -> bool:
    """>= 4 words, mostly Latin script, and English rather than romanised Hindi."""
    words = re.findall(r"[^\s,.!?।]+", text)
    if len(words) < 4:
        return False
    latin = [w for w in words if re.fullmatch(r"[A-Za-z0-9'₹-]+", w)]
    if len(latin) / len(words) < 0.8:
        return False
    lw = {w.lower() for w in latin}
    # "do" and "the" are both English and romanised Hindi; require clear English function words.
    eng = len(lw & (ENGLISH_FUNCTION_WORDS - {"do", "the"}))
    hin = len(lw & (HINDI_ROMAN_WORDS - {"do", "the"}))
    return eng >= 2 and eng > hin


def asks_for_english(text: str) -> bool:
    return SWITCH_TO_ENGLISH.search(text) is not None
