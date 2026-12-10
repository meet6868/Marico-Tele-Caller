"""Every line spoken by code (design 2, 9). Hindi in Devanagari with brand names in Latin and Western digits.

Tamil templates are not written yet: Tamil calls use English templates until a native speaker writes them (5.3).
"""
from __future__ import annotations

T = {
    "hi": {
        "greeting": "नमस्ते! मैं Marico की AI सहायक बोल रही हूँ। क्या मेरी बात {shop} से हो रही है?",
        "thanks": "धन्यवाद!",
        "opener": "{item} कितने बचे हैं? पिछली बार आपने {last} लिए थे।",
        "opener_nohist": "आज क्या भेजना है?",
        "have_offer": "{have} बचे हैं, तो {qty} भेज दूँ?",
        "have_zero_offer": "ठीक है, तो {qty} भेज दूँ?",
        "have_unknown_offer": "कोई बात नहीं, अंदाज़े से {qty} भेज दूँ?",
        "not_needed": "फिर अभी ज़रूरत नहीं लगती।",
        "done": "हो गया: {item}, {qty} {unit}।",
        "done_now": "हो गया: {item}, अब {qty} {unit}।",
        "rb_ok": "ठीक है।",
        "removed": "हटा दिया: {item}।",
        "not_in_cart": "{item} ऑर्डर में नहीं है।",
        "anything_else": "और कुछ?",
        "pitch_one": "{a} के {qa} भी भेज दूँ?",
        "pitch_two": "{a} के {qa} और {b} के {qb} भी भेज दूँ?",
        "stock_limit": "अभी सिर्फ {avail} available हैं; {avail} भेज दूँ और बाकी {short} के लिए याद दिला दूँ?",
        "oos_alt": "{item} अभी खत्म है। {alt} के {qty} चलेगा? ₹{price} का एक।",
        "oos_alt_noqty": "{item} अभी खत्म है। {alt} चलेगा? ₹{price} का एक। कितने भेजूँ?",
        "oos": "{item} अभी स्टॉक में नहीं है।",
        "ask_which_hist": "आप {hist} लेते हैं, वही चाहिए या {others}?",
        "ask_which": "{options}, कौन सा चाहिए?",
        "or": "या",
        "not_found": "यह अभी मेरी लिस्ट में नहीं है।",
        "ask_box": "{n} {boxword} में कितने {unit}?",
        "ask_box_nocount": "कितने {unit}?",
        "ask_vague_hist": "कितने भेजूँ? पिछली बार {last} लिए थे।",
        "ask_qty": "{item} कितने भेजूँ?",
        "ask_bare": "{n} और, या कुल {n}?",
        "ask_volume": "{item} का एक पैक {pack} का है। कितने पैक भेजूँ?",
        "ask_combined": "{sku_q} और {qty_q}",
        "cs_tradeup": "आप 200 ml अच्छा बेचते हैं। {item} भी रखिए, ₹{price} का, MRP ₹{mrp}। {qty} {unit} से शुरू करें?",
        "cs_new_family": "{seller} आपके यहाँ अच्छा चलता है। {item} भी रखिए, ₹{price} का, MRP ₹{mrp}। {qty} {unit} से शुरू करें?",
        "cs_new": "{item} भी रखिए, ₹{price} का, MRP ₹{mrp}। {qty} {unit} से शुरू करें?",
        "cs_due": "{item} भी खत्म होने वाला होगा। {qty} {unit} भेज दूँ? ₹{price} का एक।",
        "cs_no": "कोई बात नहीं।",
        "rb_line": "{item}, {qty} {unit}, {value} रुपये",
        "readback": "आपका ऑर्डर: {lines}। कुल {total} रुपये। क्या मैं यह ऑर्डर कन्फर्म कर दूँ?",
        "confirm_short": "ऑर्डर कन्फर्म कर दूँ?",
        "gate_retry": "क्या मैं ऑर्डर कन्फर्म कर दूँ, हाँ या ना?",
        "confirmed": "ऑर्डर कन्फर्म हो गया, डिस्ट्रीब्यूटर को भेज दिया है। धन्यवाद!",
        "confirm_no": "ठीक है, क्या बदलना है?",
        "stock_changed": "{item} का स्टॉक अभी {n} ही है, तो {n} कर दिया।",
        "stock_gone": "{item} अभी खत्म हो गया, ऑर्डर से हटा दिया।",
        "cart_empty": "ऑर्डर में अभी कुछ नहीं है। क्या भेजना है?",
        "unclear1": "माफ़ कीजिए, ठीक से सुनाई नहीं दिया। फिर से बोलेंगे?",
        "unclear2": "आवाज़ साफ़ नहीं आ रही। क्या मैं बाद में call करूँ, या किसी साथी से बात कराऊँ?",
        "discount": "मैं डिस्काउंट नहीं दे सकती, रेट billing price ही रहेगा।",
        "price_unsure": "रेट मैं अभी कन्फर्म करके बताती हूँ।",
        "complaint": "आपकी शिकायत मैंने टीम को भेज दी है, वे आपसे संपर्क करेंगे।",
        "callback": "ठीक है, मैं {when} फिर call करूँगी। धन्यवाद!",
        "dnc": "ठीक है, आगे से call नहीं करेंगे। धन्यवाद!",
        "escalation": "ठीक है, हमारी sales team आपसे जल्दी संपर्क करेगी। धन्यवाद!",
        "not_interested": "कोई बात नहीं, धन्यवाद! आपका दिन अच्छा रहे।",
        "wrong_person": "माफ़ कीजिए, गलत नंबर लग गया। धन्यवाद!",
        "filler": "जी, एक सेकंड।",
        "idle": "क्या आप लाइन पर हैं?",
        "llm_down": "माफ़ कीजिए, अभी तकनीकी दिक्कत है। मैं थोड़ी देर में फिर call करूँगी।",
        "units": {"piece": "पीस", "1-litre pack": "पैक", "5-litre pack": "पैक", "sachet": "सैशे"},
        "boxword": "box",
        "today_at": "आज {t} बजे",
        "tomorrow_at": "कल {t} बजे",
        "date_at": "{d} को {t} बजे",
    },
    "en": {
        "greeting": "Namaste! I'm Marico's AI assistant. Am I speaking with {shop}?",
        "thanks": "Thank you!",
        "opener": "How many {item} do you have left? Last time you took {last}.",
        "opener_nohist": "What would you like to order today?",
        "have_offer": "With {have} left, shall I send {qty}?",
        "have_zero_offer": "Okay, shall I send {qty}?",
        "have_unknown_offer": "No problem. Going by your usual, shall I send {qty}?",
        "not_needed": "Then you don't need it right now.",
        "done": "Done: {item}, {qty} {unit}.",
        "done_now": "Done: {item}, now {qty} {unit}.",
        "rb_ok": "Okay.",
        "removed": "Removed: {item}.",
        "not_in_cart": "{item} is not in the order.",
        "anything_else": "Anything else?",
        "pitch_one": "Shall I also send {qa} of {a}?",
        "pitch_two": "Shall I also send {qa} of {a} and {qb} of {b}?",
        "stock_limit": "Only {avail} are available right now. Shall I send {avail} and remind you about the other {short}?",
        "oos_alt": "{item} is out of stock. Would {qty} of {alt} work? It's ₹{price} each.",
        "oos_alt_noqty": "{item} is out of stock. Would {alt} work? It's ₹{price} each. How many?",
        "oos": "{item} is not in stock right now.",
        "ask_which_hist": "You usually take {hist}. Is it that one, or {others}?",
        "ask_which": "Which one: {options}?",
        "or": "or",
        "not_found": "That's not on my list right now.",
        "ask_box": "How many {unit} are in {n} {boxword}?",
        "ask_box_nocount": "How many {unit}?",
        "ask_vague_hist": "How many shall I send? Last time you took {last}.",
        "ask_qty": "How many {item} shall I send?",
        "ask_bare": "{n} more, or {n} in total?",
        "ask_volume": "One pack of {item} is {pack}. How many packs shall I send?",
        "ask_combined": "{sku_q} And {qty_q}",
        "cs_tradeup": "Your 200 ml sells well. Try {item} too, ₹{price} each, MRP ₹{mrp}. Shall we start with {qty} {unit}?",
        "cs_new_family": "{seller} sells well at your shop. Try {item} too, ₹{price} each, MRP ₹{mrp}. Shall we start with {qty} {unit}?",
        "cs_new": "Try {item} too, ₹{price} each, MRP ₹{mrp}. Shall we start with {qty} {unit}?",
        "cs_due": "{item} must be running low too. Shall I send {qty} {unit}? It's ₹{price} each.",
        "cs_no": "No problem.",
        "rb_line": "{item}, {qty} {unit}, {value} rupees",
        "readback": "Your order: {lines}. Total {total} rupees. Shall I confirm this order?",
        "confirm_short": "Shall I confirm the order?",
        "gate_retry": "Shall I confirm the order, yes or no?",
        "confirmed": "Your order is confirmed and sent to the distributor. Thank you!",
        "confirm_no": "Okay, what would you like to change?",
        "stock_changed": "Only {n} {item} are in stock now, so I've made it {n}.",
        "stock_gone": "{item} just went out of stock, so I've removed it.",
        "cart_empty": "The order is empty right now. What would you like?",
        "unclear1": "Sorry, I didn't catch that. Could you say it again?",
        "unclear2": "The line isn't clear. Shall I call you back later, or connect you to a colleague?",
        "discount": "I can't give a discount; the rate stays at the billing price.",
        "price_unsure": "Let me confirm that rate and get back to you.",
        "complaint": "I've passed your complaint to the team; they will contact you.",
        "callback": "Sure, I'll call you {when}. Thank you!",
        "dnc": "Understood, we won't call again. Thank you!",
        "escalation": "Sure, our sales team will contact you shortly. Thank you!",
        "not_interested": "No problem, thank you! Have a good day.",
        "wrong_person": "Sorry, wrong number. Thank you!",
        "filler": "One second, please.",
        "idle": "Are you still on the line?",
        "llm_down": "Sorry, we have a technical problem. I'll call you back shortly.",
        "units": {"piece": "pieces", "1-litre pack": "packs", "5-litre pack": "packs", "sachet": "sachets"},
        "boxword": "boxes",
        "today_at": "today at {t}",
        "tomorrow_at": "tomorrow at {t}",
        "date_at": "on {d} at {t}",
    },
}


def lang_key(lang: str) -> str:
    return lang if lang in T else "en"


def say(lang: str, key: str, **kw) -> str:
    return T[lang_key(lang)][key].format(**kw)


def unit_word(lang: str, unit: str) -> str:
    return T[lang_key(lang)]["units"].get(unit, unit)


def inr(n: int) -> str:
    """Indian digit grouping: 4560 -> 4,560; 123456 -> 1,23,456."""
    s = str(int(n))
    if len(s) <= 3:
        return s
    head, tail = s[:-3], s[-3:]
    parts = []
    while len(head) > 2:
        parts.insert(0, head[-2:])
        head = head[:-2]
    if head:
        parts.insert(0, head)
    return ",".join(parts + [tail])
