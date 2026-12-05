"""Scripted dialogue brain for the mock live adapter (keyless demo and tests).

It is not a language model: it detects a few intents in Hindi, Telugu, Tamil and English
(native or Roman script), calls the REAL tools through the bridge, and composes short
replies from the real tool results, safety passages first, with citations. It covers the
demo plant's scripted scenarios: diagnose, cite, check spares, propose / confirm a work
order, approval, correction ("60 nahi, 20"), undo, escalation and interruption.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from kaam_saathi.knowledge.text import code_key, detect_language, find_codes, normalise, tokenize

CallTool = Callable[[str, dict[str, Any]], Awaitable[dict[str, Any]]]

# ------------------------------------------------------------------- intents
YES = {
    "haan", "han", "haa", "ha", "yes", "yeah", "yep", "ok", "okay", "theek", "thik", "confirm",
    "karo", "kardo", "avunu", "sare", "aama", "aamaa", "sari", "seri", "हाँ", "हां", "ठीक",
    "करो", "అవును", "సరే", "చేయండి", "ஆமா", "ஆமாம்", "சரி", "பண்ணுங்க", "right", "correct",
    "sahi", "सही", "కరెక్ట్",
}  # fmt: skip
NO = {"no", "nahi", "nahin", "mat", "vaddu", "venda", "vendam", "नहीं", "వద్దు", "வேண்டாம்"}
UNDO = {"undo", "cancel", "wapas", "vapas", "galti", "radd", "raddu", "venakki", "rathu",
        "वापस", "रद्द", "గలతీ", "రద్దు", "వెనక్కి", "ரத்து", "கேன்சல்"}  # fmt: skip
STATUS = {"approval", "status", "manzoor", "approve", "approved", "स्टेटस", "అప్రూవల్", "அப்ரூவல்"}
ESCALATE = {"senior", "escalate", "engineer", "bulao", "सीनियर", "इंजीनियर", "సీనియర్", "சீனியர்"}
WORK_ORDER = {"wo", "jobcard", "वर्क", "ऑर्डर", "వర్క్", "ఆర్డర్", "வொர்க்", "ஆர்டர்"}
RESERVE = {"reserve", "book", "block", "रिज़र्व", "बुक", "రిజర్వ్", "ரிசர்வ்"}
SPARES = {"spare", "spares", "part", "parts", "stock", "kit", "store", "available",
          "स्पेयर", "पार्ट", "स्टॉक", "किट", "స్పేర్", "పార్ట్", "స్టాక్", "కిట్",
          "ஸ்பேர்", "பார்ட்", "ஸ்டாக்", "கிட்"}  # fmt: skip
HISTORY = {"history", "pichhli", "pichli", "pehle", "itihas", "इतिहास", "చరిత్ర", "வரலாறு"}
LOG = {"log", "entry", "note", "दर्ज", "లాగ్", "பதிவு"}
MINUTES = r"(?:min|mins|minute|minutes|minit|nimisham|nimishalu|nimidam|मिनट|నిమిషాలు|நிமிடம்)"
CORRECTION = re.compile(
    r"(\d+)\s*(?:nahi|nahin|not|kaadu|illa|illai|नहीं|కాదు|இல்ல|இல்லை)\s*[,.\s]*(?:but\s+|balki\s+)?(\d+)",
    re.I,
)
CORRECTION_EN = re.compile(r"\bnot\s+(\d+)\s*[,.\s]+(\d+)", re.I)

# ----------------------------------------------------------------- templates
T: dict[str, dict[str, str]] = {
    "en": {
        "safety": "Safety first: {s}",
        "meaning": "{code}: {s}",
        "history": "Same fault before, {cite}: {s}",
        "tip": "Senior's tip, {cite}: {s}",
        "wiki": "{cite}: {s}",
        "offer_spares": "Shall I check the spare part in the store?",
        "not_found": "I could not find this in the plant's documents. Shall I send it to the senior engineer?",
        "ask_machine": "Which machine and which error code is showing?",
        "spares": "{name} {id} is in {location}: {available} available, {price} each.",
        "spares_none": "That part is not available in the store.",
        "offer_wo": "Shall I create a work order with it?",
        "readback": "I will do this: {summary}{approval} Please say yes to confirm.",
        "approval": " It needs supervisor approval because {reason}.",
        "sent": "Sent to the supervisor for approval. I will tell you as soon as they decide.",
        "done": "Done. {what} You can say undo within two minutes.",
        "approved": "Good news: supervisor {by} approved it. {what}{note}",
        "rejected": "Supervisor {by} rejected it.{note}",
        "undone": "Undone. {what}",
        "escalated": "I have sent this to the senior engineer queue. They will call you.",
        "nothing": "There is nothing pending to confirm.",
        "cancelled": "Okay, I have dropped that proposal.",
        "error": "I could not do that: {what}",
        "history_summary": "{machine}: last repair {date}, {code} {title}, took {ttf} minutes. Most frequent fault: {top}.",
        "status": "Action {id} is {status}.",
        "correction": "Corrected.",
        "machine_unknown": "Which machine is it? Please say the machine number, like P-301.",
        "photo_confirm": "I see error {code} on {machine}, right?",
        "photo_machine": "This is {machine}, {model}. Which error code is showing?",
        "photo_unread": "I could not read a machine or an error code in that photo. Please say the machine and the code.",
        "photo_retry": "Okay. Please say the machine and the error code.",
        "fallback": "The connection to Gemini dropped, so I am continuing in demo mode with the same plant data. Please say your last question again.",
        "greeting": "Kaam-Saathi here. Which machine is it, and what does it show? On the keypad, 1 means yes and 2 means no.",
        "wo_created": "{wo} created",
        "reserved": "{parts} reserved",
        "note": " Note: {note}",
    },
    "hi": {
        "safety": "पहले सेफ्टी: {s}",
        "meaning": "{code}: {s}",
        "history": "पहले भी यही हुआ था, {cite}: {s}",
        "tip": "सीनियर की टिप, {cite}: {s}",
        "wiki": "{cite}: {s}",
        "offer_spares": "स्टोर में स्पेयर पार्ट चेक करूँ?",
        "not_found": "प्लांट के डॉक्युमेंट्स में यह नहीं मिला। सीनियर इंजीनियर को भेज दूँ?",
        "ask_machine": "कौन सी मशीन है और कौन सा एरर कोड दिख रहा है?",
        "spares": "{name} {id} {location} में है: {available} उपलब्ध, {price} प्रति पीस।",
        "spares_none": "यह पार्ट स्टोर में उपलब्ध नहीं है।",
        "offer_wo": "इसके साथ वर्क ऑर्डर बना दूँ?",
        "readback": "मैं यह करूँगा: {summary}{approval} कन्फर्म करने के लिए हाँ बोलिए।",
        "approval": " इसके लिए सुपरवाइज़र अप्रूवल चाहिए, क्योंकि {reason}।",
        "sent": "सुपरवाइज़र को अप्रूवल के लिए भेज दिया। फ़ैसला आते ही बताऊँगा।",
        "done": "हो गया। {what} गलती हो तो दो मिनट में undo बोलिए।",
        "approved": "सुपरवाइज़र {by} ने अप्रूव कर दिया। {what}{note}",
        "rejected": "सुपरवाइज़र {by} ने रिजेक्ट कर दिया।{note}",
        "undone": "वापस कर दिया। {what}",
        "escalated": "सीनियर इंजीनियर की क्यू में भेज दिया है, वे आपको कॉल करेंगे।",
        "nothing": "अभी कन्फर्म करने के लिए कुछ पेंडिंग नहीं है।",
        "cancelled": "ठीक है, वह प्रस्ताव हटा दिया।",
        "error": "यह नहीं हो पाया: {what}",
        "history_summary": "{machine}: आख़िरी रिपेयर {date}, {code} {title}, {ttf} मिनट लगे। सबसे ज़्यादा फ़ॉल्ट: {top}।",
        "status": "एक्शन {id}: {status}।",
        "correction": "ठीक किया।",
        "machine_unknown": "कौन सी मशीन है? मशीन नंबर बोलिए, जैसे P-301।",
        "photo_confirm": "मुझे {machine} पर एरर {code} दिख रहा है, सही?",
        "photo_machine": "यह {machine} है, {model}। कौन सा एरर कोड दिख रहा है?",
        "photo_unread": "फ़ोटो में मशीन या एरर कोड नहीं पढ़ पाया। मशीन और कोड बोलिए।",
        "photo_retry": "ठीक है। मशीन और एरर कोड बोलिए।",
        "fallback": "Gemini से कनेक्शन टूट गया, इसलिए मैं उसी प्लांट डेटा के साथ डेमो मोड में चल रहा हूँ। अपना पिछला सवाल फिर से बोलिए।",
        "greeting": "नमस्ते, काम-साथी बोल रहा हूँ। कौन सी मशीन है और उस पर क्या दिख रहा है? कीपैड पर हाँ के लिए 1, ना के लिए 2 दबाइए।",
        "wo_created": "{wo} बन गया",
        "reserved": "{parts} रिज़र्व हो गया",
        "note": " नोट: {note}",
    },
    "hi-en": {
        "safety": "Pehle safety: {s}",
        "meaning": "{code}: {s}",
        "history": "Pehle bhi aisa hua tha, {cite}: {s}",
        "tip": "Senior ka tip, {cite}: {s}",
        "wiki": "{cite}: {s}",
        "offer_spares": "Store mein spare part check karun?",
        "not_found": "Plant ke documents mein yeh nahi mila. Senior engineer ko bhej doon?",
        "ask_machine": "Kaunsi machine hai aur kaunsa error code dikh raha hai?",
        "spares": "{name} {id} {location} mein hai: {available} available, {price} per piece.",
        "spares_none": "Yeh part store mein available nahi hai.",
        "offer_wo": "Iske saath work order bana doon?",
        "readback": "Main yeh karunga: {summary}{approval} Confirm karne ke liye haan boliye.",
        "approval": " Iske liye supervisor approval chahiye, kyunki {reason}.",
        "sent": "Supervisor ko approval ke liye bhej diya. Faisla aate hi bataunga.",
        "done": "Ho gaya. {what} Galti ho toh do minute mein undo boliye.",
        "approved": "Supervisor {by} ne approve kar diya. {what}{note}",
        "rejected": "Supervisor {by} ne reject kar diya.{note}",
        "undone": "Wapas kar diya. {what}",
        "escalated": "Senior engineer ki queue mein bhej diya hai, woh aapko call karenge.",
        "nothing": "Abhi confirm karne ke liye kuch pending nahi hai.",
        "cancelled": "Theek hai, woh proposal hata diya.",
        "error": "Yeh nahi ho paya: {what}",
        "history_summary": "{machine}: aakhri repair {date}, {code} {title}, {ttf} minute lage. Sabse zyada fault: {top}.",
        "status": "Action {id}: {status}.",
        "correction": "Theek kar diya.",
        "machine_unknown": "Kaunsi machine hai? Machine number boliye, jaise P-301.",
        "photo_confirm": "Mujhe {machine} par error {code} dikh raha hai, sahi?",
        "photo_machine": "Yeh {machine} hai, {model}. Kaunsa error code dikh raha hai?",
        "photo_unread": "Photo mein machine ya error code padh nahi paaya. Machine aur code boliye.",
        "photo_retry": "Theek hai. Machine aur error code boliye.",
        "fallback": "Gemini se connection toot gaya, isliye main usi plant data ke saath demo mode mein chal raha hoon. Apna pichhla sawaal phir se boliye.",
        "greeting": "Namaste, Kaam-Saathi bol raha hoon. Kaun si machine hai aur us par kya dikh raha hai? Keypad par haan ke liye 1, na ke liye 2 dabaiye.",
        "wo_created": "{wo} ban gaya",
        "reserved": "{parts} reserve ho gaya",
        "note": " Note: {note}",
    },
    "te": {
        "safety": "ముందు సేఫ్టీ: {s}",
        "meaning": "{code}: {s}",
        "history": "ఇంతకు ముందు కూడా ఇలా జరిగింది, {cite}: {s}",
        "tip": "సీనియర్ టిప్, {cite}: {s}",
        "wiki": "{cite}: {s}",
        "offer_spares": "స్టోర్ లో స్పేర్ పార్ట్ చెక్ చేయమంటారా?",
        "not_found": "ప్లాంట్ డాక్యుమెంట్స్ లో ఇది దొరకలేదు. సీనియర్ ఇంజనీర్ కి పంపమంటారా?",
        "ask_machine": "ఏ మెషిన్, ఏ ఎర్రర్ కోడ్ వస్తోంది?",
        "spares": "{name} {id} {location} లో ఉంది: {available} అందుబాటులో, ఒక్కటి {price}.",
        "spares_none": "ఆ పార్ట్ స్టోర్ లో లేదు.",
        "offer_wo": "దీనితో వర్క్ ఆర్డర్ చేయమంటారా?",
        "readback": "నేను ఇది చేస్తాను: {summary}{approval} కన్ఫర్మ్ చేయడానికి అవును అనండి.",
        "approval": " దీనికి సూపర్వైజర్ అప్రూవల్ కావాలి, ఎందుకంటే {reason}.",
        "sent": "సూపర్వైజర్ అప్రూవల్ కి పంపాను. నిర్ణయం రాగానే చెప్తాను.",
        "done": "అయిపోయింది. {what} తప్పైతే రెండు నిమిషాల్లో undo అనండి.",
        "approved": "సూపర్వైజర్ {by} అప్రూవ్ చేశారు. {what}{note}",
        "rejected": "సూపర్వైజర్ {by} రిజెక్ట్ చేశారు.{note}",
        "undone": "వెనక్కి తీసుకున్నాను. {what}",
        "escalated": "సీనియర్ ఇంజనీర్ క్యూ కి పంపాను, వారు కాల్ చేస్తారు.",
        "nothing": "కన్ఫర్మ్ చేయడానికి ఏమీ పెండింగ్ లో లేదు.",
        "cancelled": "సరే, ఆ ప్రపోజల్ తీసేశాను.",
        "error": "అది కుదరలేదు: {what}",
        "history_summary": "{machine}: చివరి రిపేర్ {date}, {code} {title}, {ttf} నిమిషాలు పట్టింది. ఎక్కువ ఫాల్ట్: {top}.",
        "status": "యాక్షన్ {id}: {status}.",
        "correction": "సరిచేశాను.",
        "machine_unknown": "ఏ మెషిన్? మెషిన్ నంబర్ చెప్పండి, ఉదాహరణకు P-301.",
        "photo_confirm": "{machine} మీద ఎర్రర్ {code} కనిపిస్తోంది, కరెక్టేనా?",
        "photo_machine": "ఇది {machine}, {model}. ఏ ఎర్రర్ కోడ్ వస్తోంది?",
        "photo_unread": "ఫోటోలో మెషిన్ లేదా ఎర్రర్ కోడ్ చదవలేకపోయాను. మెషిన్, కోడ్ చెప్పండి.",
        "photo_retry": "సరే. మెషిన్, ఎర్రర్ కోడ్ చెప్పండి.",
        "fallback": "Gemini కనెక్షన్ పోయింది, అందుకే అదే ప్లాంట్ డేటాతో డెమో మోడ్‌లో కొనసాగుతున్నాను. మీ చివరి ప్రశ్నను మళ్ళీ చెప్పండి.",
        "greeting": "నమస్తే, కామ్-సాథీ మాట్లాడుతున్నాను. ఏ మెషిన్, దాని మీద ఏమి కనిపిస్తోంది? కీప్యాడ్‌లో అవును కోసం 1, కాదు కోసం 2 నొక్కండి.",
        "wo_created": "{wo} క్రియేట్ అయింది",
        "reserved": "{parts} రిజర్వ్ అయింది",
        "note": " నోట్: {note}",
    },
    "ta": {
        "safety": "முதலில் பாதுகாப்பு: {s}",
        "meaning": "{code}: {s}",
        "history": "முன்னாடியும் இப்படி ஆச்சு, {cite}: {s}",
        "tip": "சீனியர் டிப், {cite}: {s}",
        "wiki": "{cite}: {s}",
        "offer_spares": "ஸ்டோரில் ஸ்பேர் பார்ட் செக் பண்ணட்டுமா?",
        "not_found": "பிளான்ட் ஆவணங்களில் இது கிடைக்கவில்லை. சீனியர் இன்ஜினியருக்கு அனுப்பட்டுமா?",
        "ask_machine": "எந்த மெஷின், எந்த எரர் கோடு வருது?",
        "spares": "{name} {id} {location}-ல் இருக்கு: {available} கிடைக்கும், ஒன்று {price}.",
        "spares_none": "அந்த பார்ட் ஸ்டோரில் இல்லை.",
        "offer_wo": "இதை வைத்து வொர்க் ஆர்டர் போடட்டுமா?",
        "readback": "நான் இதைச் செய்வேன்: {summary}{approval} உறுதி செய்ய ஆமா சொல்லுங்க.",
        "approval": " இதற்கு சூப்பர்வைசர் அனுமதி வேண்டும், ஏனெனில் {reason}.",
        "sent": "சூப்பர்வைசர் அனுமதிக்கு அனுப்பிட்டேன். முடிவு வந்ததும் சொல்றேன்.",
        "done": "முடிஞ்சது. {what} தவறு என்றால் இரண்டு நிமிடத்தில் undo சொல்லுங்க.",
        "approved": "சூப்பர்வைசர் {by} அனுமதி கொடுத்தார். {what}{note}",
        "rejected": "சூப்பர்வைசர் {by} நிராகரித்தார்.{note}",
        "undone": "திரும்பப் பெற்றேன். {what}",
        "escalated": "சீனியர் இன்ஜினியர் வரிசைக்கு அனுப்பிட்டேன், அவர்கள் கால் பண்ணுவார்கள்.",
        "nothing": "உறுதி செய்ய எதுவும் நிலுவையில் இல்லை.",
        "cancelled": "சரி, அந்த முன்மொழிவை நீக்கிட்டேன்.",
        "error": "அது முடியவில்லை: {what}",
        "history_summary": "{machine}: கடைசி ரிப்பேர் {date}, {code} {title}, {ttf} நிமிடம் ஆனது. அதிக ஃபால்ட்: {top}.",
        "status": "ஆக்ஷன் {id}: {status}.",
        "correction": "திருத்திட்டேன்.",
        "machine_unknown": "எந்த மெஷின்? மெஷின் எண்ணைச் சொல்லுங்க, உதாரணம் P-301.",
        "photo_confirm": "{machine}-ல் எரர் {code} தெரிகிறது, சரியா?",
        "photo_machine": "இது {machine}, {model}. எந்த எரர் கோட் வருகிறது?",
        "photo_unread": "போட்டோவில் மெஷின் அல்லது எரர் கோட் படிக்க முடியவில்லை. மெஷின், கோட் சொல்லுங்க.",
        "photo_retry": "சரி. மெஷின், எரர் கோட் சொல்லுங்க.",
        "fallback": "Gemini இணைப்பு துண்டிக்கப்பட்டது, அதனால் அதே பிளான்ட் தரவுடன் டெமோ மோடில் தொடர்கிறேன். உங்கள் கடைசி கேள்வியை மீண்டும் சொல்லுங்க.",
        "greeting": "வணக்கம், காம்-சாத்தி பேசுகிறேன். எந்த மெஷின், அதில் என்ன தெரிகிறது? கீபேடில் ஆம் என்றால் 1, இல்லை என்றால் 2 அழுத்துங்க.",
        "wo_created": "{wo} உருவாக்கப்பட்டது",
        "reserved": "{parts} ரிசர்வ் செய்யப்பட்டது",
        "note": " குறிப்பு: {note}",
    },
}

PART_WORDS = {
    "seal": "seal kit", "सील": "seal kit", "సీల్": "seal kit", "சீல்": "seal kit",
    "impeller": "impeller", "bearing": "bearing", "बेयरिंग": "bearing", "బేరింగ్": "bearing",
    "filter": "filter", "belt": "belt", "heater": "heater band", "thermocouple": "thermocouple",
    "roller": "idler roller", "oil": "oil", "sensor": "sensor", "valve": "valve",
}  # fmt: skip


def reply_language(text: str, fallback: str = "en") -> str:
    """Template set for the reply: native script, Roman Hinglish, or English.

    One- or two-word Latin replies ("undo", "ok") keep the previous language."""
    lang = detect_language(text)
    if lang == "en" and len(text.split()) <= 2:
        return fallback
    if lang in T:
        return lang
    base = lang.split("-")[0]
    return base if base in T else fallback


def _words(text: str) -> set[str]:
    return set(tokenize(text)) | set(normalise(text).split())


def _has(words: set[str], vocab: set[str]) -> bool:
    return bool(words & {normalise(v) for v in vocab})


def _clip(text: str, n: int = 160) -> str:
    text = re.sub(r"\s+", " ", text).strip(" |-*#")
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


KEY_SAFETY = ("isolat", "lock", "padlock", "tag", "verify", "zero", "release", "bleed", "v-3",
              "ताला", "लॉक", "शून्य", "लॉकआउट", "ఐసోలేట్", "లాక్", "பூட்டு")  # fmt: skip


def _steps(text: str, k: int = 3) -> str:
    """The key lock-out steps (isolate, lock and tag, verify zero energy), short."""
    lines = [ln.strip() for ln in text.splitlines()]
    steps = [re.sub(r"^\s*\d+[.)]\s*", "", ln) for ln in lines if re.match(r"^\s*\d+[.)]\s+", ln)]
    if not steps:
        body = [ln for ln in lines[1:] if ln and not ln.startswith("#")]
        return _clip(" ".join(body), 220)
    key = [st for st in steps if any(w in st.lower() for w in KEY_SAFETY)] or steps
    return "; ".join(_clip(st.replace("**", ""), 90) for st in key[:k])


_SKIP_LINE = ("machine:", "reported:", "time to fix", "parts used", "ticket #", "applies to")


def _best_line(text: str, query_tokens: set[str], codes: list[str], need_code: bool = False) -> str:
    """The line of a passage that best matches the question (codes count most)."""
    keys = {code_key(c) for c in codes}
    best, score = "", -1.0
    for raw in text.splitlines():
        ln = raw.strip()
        low = ln.lower()
        if len(ln) < 12 or ln.startswith(("#", "|---", "| ---")) or set(ln) <= {"|", "-", " "}:
            continue
        if low.startswith(_SKIP_LINE):
            continue
        toks = set(tokenize(ln))
        has_code = bool(keys & toks)
        if need_code and not has_code:
            continue
        s = float(len(toks & query_tokens) + (3 if has_code else 0))
        if s > score:
            best, score = ln, s
    return _clip(best.replace("|", " ").replace("**", ""), 140)


def _ticket_line(text: str) -> str:
    """Cause and fix of a past ticket, short."""
    fields = {}
    for ln in text.splitlines():
        key, _, val = ln.partition(":")
        if key.strip().lower() in ("cause", "action") and val.strip():
            fields[key.strip().lower()] = val.strip()
    if not fields:
        return ""
    cause = _clip(fields.get("cause", ""), 90)
    action = _clip(fields.get("action", ""), 100)
    return f"{cause} → {action}" if cause and action else cause or action


def _other_code_only(text: str, code: str | None) -> bool:
    """True if the passage names fault codes but not this one."""
    if not code:
        return False
    found = {code_key(c) for c in find_codes(text) if not c.startswith(("SP-", "SOP-"))}
    found -= {code_key(c) for c in find_codes(text) if re.match(r"^(P|L|AC|CV|HP|IM)-", c)}
    return bool(found) and code_key(code) not in found and code_key(code) not in set(tokenize(text))


def _step_count(text: str) -> int:
    return len(re.findall(r"^\s*\d+[.)]\s+", text, flags=re.M))


def _resolve_code(text: str, passages: list[dict[str, Any]]) -> str | None:
    """A bare number ("alarm 2045") matched to a code seen in the results ("AL-2045")."""
    numbers = set(re.findall(r"\b\d{2,5}\b", normalise(text)))
    if not numbers:
        return None
    for p in passages:
        for c in find_codes(p.get("text", "")):
            if c.split("-")[-1] in numbers and not c.startswith(("SP-", "P-", "L-", "SOP-")):
                return c
    return None


@dataclass
class BrainState:
    language: str = "en"
    machine_id: str | None = None
    code: str | None = None
    offer: str | None = None  # next step offered: spares | work_order
    part_id: str | None = None
    pending_action: str | None = None
    pending_kind: str | None = None
    pending_details: dict[str, Any] = field(default_factory=dict)
    last_action: str | None = None
    history: list[str] = field(default_factory=list)
    photo: str | None = None  # "<machine> <code>" read from a photo, awaiting confirmation


class ScriptedBrain:
    def __init__(self) -> None:
        self.state = BrainState()

    def t(self, key: str, **kw: Any) -> str:
        return T.get(self.state.language, T["en"])[key].format(**kw)

    # --------------------------------------------------------------- main entry
    async def respond(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        st.language = reply_language(text, st.language)
        st.history.append(text)
        words = _words(text)
        codes = find_codes(text)
        for c in codes:
            if c.startswith(("SP-",)):
                st.part_id = c
        corr = CORRECTION.search(text) or CORRECTION_EN.search(text)
        if corr and st.pending_action:
            return await self._correct(int(corr.group(1)), int(corr.group(2)), call)
        if _has(words, UNDO):
            return await self._undo(call)
        if _has(words, ESCALATE):
            return await self._escalate(text, call)
        if _has(words, STATUS) and st.last_action and not codes:
            return await self._status(call)
        wants_wo = _has(words, WORK_ORDER) or "work order" in normalise(text)
        if _has(words, RESERVE):
            return await self._propose_reserve(call)
        if wants_wo:
            return await self._propose_wo(text, call)
        if _has(words, SPARES):
            return await self._spares(text, call)
        if _has(words, LOG) and ("fault" in words or "log" in words):
            return await self._propose_log(text, call)
        if _has(words, HISTORY):
            return await self._history(call)
        is_yes = bool(words & {normalise(y) for y in YES}) and len(words) <= 6
        if st.photo is not None and not st.pending_action:
            seen, st.photo = st.photo, None
            if is_yes:  # confirmed what the photo showed: search it now
                return await self._diagnose(seen, call)
            if (words & {normalise(n) for n in NO}) and len(words) <= 4:
                return [self.t("photo_retry")]
        if is_yes and st.pending_action:
            return await self._confirm(call)
        if is_yes and st.offer:
            return await (
                self._spares(text, call) if st.offer == "spares" else self._propose_wo(text, call)
            )
        if (words & {normalise(n) for n in NO}) and len(words) <= 4:
            if st.pending_action:
                st.pending_action = None
                return [self.t("cancelled")]
            st.offer = None
            return [self.t("cancelled")]
        if is_yes:
            return [self.t("nothing")]
        return await self._diagnose(text, call)

    # ---------------------------------------------------------------- intents
    async def _diagnose(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        from kaam_saathi.gemini.text import MockText

        query_en = await MockText().rewrite_query_en(text)
        args: dict[str, Any] = {"query": text, "query_en": query_en}
        if st.machine_id and not find_codes(text):
            args["machine_id"] = st.machine_id
        res = await call("search_knowledge", args)
        if not res.get("found"):
            st.offer = "escalate"
            if not res.get("machine_id") and not st.machine_id:
                return [self.t("ask_machine")]
            return [self.t("not_found")]
        st.machine_id = res.get("machine_id") or st.machine_id
        codes = [c for c in find_codes(text) if not c.startswith("SP-")]
        machine_codes = [c for c in codes if c != st.machine_id]
        if machine_codes:
            st.code = machine_codes[0]
        passages = res["passages"]
        if not machine_codes:
            st.code = _resolve_code(text, passages) or st.code
        q_tokens = set(tokenize(text + " " + query_en))
        code_list = [st.code] if st.code else []
        out: list[str] = []
        safety = [p for p in passages if p["safety"]]
        if safety:
            p = max(safety, key=lambda p: (_step_count(p["text"]), -passages.index(p)))
            out.append(self.t("safety", s=_steps(p["text"])) + f" ({p['cite']})")
        # Spoken reply stays short: safety, code meaning, past case and ONE team tip (the
        # better-ranked of chat and wiki). Every source is still shown as a citation chip.
        # A reviewed captured fix (K10) for this machine is the team knowledge to speak first.
        team_types = ("captured", "chat", "wiki")
        candidates = [
            p
            for p in passages
            if p["type"] in team_types
            and not p["safety"]
            and not (code_list and _other_code_only(p["text"], st.code))
            and not (p["type"] == "captured" and st.machine_id and p["machine_id"] != st.machine_id)
        ]
        team = min(candidates, key=lambda p: p["type"] != "captured", default=None)
        for kind, key in (
            ("manual", "meaning"),
            ("ticket", "history"),
            ("captured", "wiki"),
            ("chat", "tip"),
            ("wiki", "wiki"),
        ):
            if kind in team_types:
                p = team if team is not None and team["type"] == kind else None
            else:
                p = next((p for p in passages if p["type"] == kind and not p["safety"]), None)
            if p is None:
                continue
            if kind == "ticket":
                line = _ticket_line(p["text"])
            else:
                line = _best_line(p["text"], q_tokens, code_list, need_code=kind == "manual")
            if not line:
                continue
            if key == "meaning":
                out.append(self.t("meaning", code=st.code or p["cite"], s=line) + f" ({p['cite']})")
            else:
                out.append(self.t(key, cite=p["cite"], s=line))
        if st.machine_id:
            st.offer = "spares"
            out.append(self.t("offer_spares"))
        return out

    def _part_query(self) -> str:
        for text in reversed(self.state.history):
            low = normalise(text)
            for word, part in PART_WORDS.items():
                if normalise(word) in low:
                    return part
        return "seal kit" if self.state.machine_id == "P-301" else "spare"

    async def _spares(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        args: dict[str, Any] = {"part_query": self._part_query()}
        if st.machine_id:
            args["machine_id"] = st.machine_id
        res = await call("check_spares", args)
        parts = res.get("parts") or []
        if not parts or parts[0]["available"] <= 0:
            st.offer = None
            return [self.t("spares_none")]
        p = parts[0]
        st.part_id = p["part_id"]
        st.offer = "work_order"
        return [
            self.t(
                "spares",
                name=p["name"],
                id=p["part_id"],
                location=p["location"],
                available=p["available"],
                price=p["unit_price"],
            ),
            self.t("offer_wo"),
        ]

    def _minutes(self, text: str) -> int | None:
        m = re.search(r"(\d+)\s*" + MINUTES, text, re.I)
        return int(m.group(1)) if m else None

    async def _propose(self, kind: str, details: dict[str, Any], call: CallTool) -> list[str]:
        st = self.state
        res = await call("propose_action", {"kind": kind, "details": details})
        if not res.get("ok", True) or "action_id" not in res:
            return [self.t("error", what=res.get("error", "refused"))]
        st.pending_action = res["action_id"]
        st.pending_kind = kind
        st.pending_details = details
        st.offer = None
        approval = (
            self.t("approval", reason=res["approval_reason"]) if res["needs_approval"] else ""
        )
        return [self.t("readback", summary=res["summary"], approval=approval)]

    async def _propose_wo(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        codes = [c for c in find_codes(text) if not c.startswith("SP-")]
        for c in codes:
            if c in ("P-301", "L-12", "AC-2", "CV-5", "HP-1", "IM-4"):
                st.machine_id = c
            else:
                st.code = c
        if not st.machine_id:
            res = await call("search_knowledge", {"query": text})
            st.machine_id = res.get("machine_id")
        if not st.machine_id:
            return [self.t("machine_unknown")]
        details: dict[str, Any] = {"machine_id": st.machine_id}
        if st.code:
            details["fault_code"] = st.code
        if st.part_id:
            details["parts"] = [{"part_id": st.part_id, "qty": 1}]
        minutes = self._minutes(text)
        if minutes:
            details["line_stop_min"] = minutes
        return await self._propose("create_work_order", details, call)

    async def _propose_reserve(self, call: CallTool) -> list[str]:
        st = self.state
        if not st.part_id:
            return await self._spares("", call)
        return await self._propose("reserve_part", {"part_id": st.part_id, "qty": 1}, call)

    async def _propose_log(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        if not st.machine_id:
            return [self.t("machine_unknown")]
        return await self._propose(
            "log_fault",
            {"machine_id": st.machine_id, "code": st.code, "symptoms": text[:200]},
            call,
        )

    async def _correct(self, old: int, new: int, call: CallTool) -> list[str]:
        st = self.state
        details = dict(st.pending_details)
        if st.pending_kind == "reserve_part" or details.get("qty") == old:
            details["qty"] = new
        elif "line_stop_min" in details or st.pending_kind == "create_work_order":
            details["line_stop_min"] = new
        else:
            return [self.t("nothing")]
        out = await self._propose(st.pending_kind or "create_work_order", details, call)
        return [self.t("correction"), *out]

    async def _confirm(self, call: CallTool) -> list[str]:
        st = self.state
        action_id = st.pending_action
        st.pending_action = None
        res = await call("confirm_action", {"action_id": action_id})
        if not res.get("ok", True):
            return [self.t("error", what=res.get("error", ""))]
        st.last_action = action_id
        if res.get("status") == "waiting_approval":
            return [self.t("sent")]
        result = res.get("result") or {}
        what = result.get("work_order") or result.get("part_id") or ""
        return [self.t("done", what=f"{action_id} {what}".strip() + ".")]

    async def _undo(self, call: CallTool) -> list[str]:
        st = self.state
        target = st.last_action or st.pending_action
        if not target:
            return [self.t("nothing")]
        res = await call("undo_action", {"action_id": target})
        if not res.get("ok", True):
            return [self.t("error", what=res.get("error", ""))]
        st.pending_action = None
        return [self.t("undone", what=res.get("message", ""))]

    async def _status(self, call: CallTool) -> list[str]:
        st = self.state
        res = await call("get_approval_status", {"action_id": st.last_action})
        return [self.t("status", id=st.last_action, status=res.get("action_status", "unknown"))]

    async def _escalate(self, text: str, call: CallTool) -> list[str]:
        st = self.state
        summary = " / ".join(st.history[-5:])
        res = await call(
            "request_escalation",
            {
                "reason": "Technician asked for a senior",
                "summary": summary,
                "machine_id": st.machine_id or "",
            },
        )
        if not res.get("ok", True):
            return [self.t("error", what=res.get("error", ""))]
        return [self.t("escalated")]

    async def _history(self, call: CallTool) -> list[str]:
        st = self.state
        if not st.machine_id:
            return [self.t("machine_unknown")]
        res = await call("get_machine_history", {"machine_id": st.machine_id})
        repairs = res.get("recent_repairs") or []
        if not repairs:
            return [self.t("not_found")]
        r = repairs[0]
        counts = res.get("fault_counts") or {}
        top = next(iter(counts), "-")
        return [
            self.t(
                "history_summary",
                machine=st.machine_id,
                date=r["date"],
                code=r.get("fault_code") or "",
                title=_clip(r["title"], 80),
                ttf=r.get("time_to_fix_min") or "?",
                top=top,
            )
        ]

    # --------------------------------------------------------------- photos
    def _photo(self, r: dict[str, Any]) -> list[str]:
        """A photo was read: confirm what it shows before searching (never search on a guess)."""
        st = self.state
        st.photo = None
        machine, codes = r.get("machine_id"), list(r.get("error_codes") or [])
        if r.get("status") != "read" or not (machine or codes):
            return [self.t("photo_unread")]
        if machine:
            st.machine_id = machine
        if codes:
            st.photo = f"{machine or ''} {codes[0]}".strip()
            st.offer = None
            return [self.t("photo_confirm", code=codes[0], machine=machine or "?")]
        return [self.t("photo_machine", machine=machine, model=r.get("model") or "")]

    # --------------------------------------------------------------- notices
    def notice(self, message: dict[str, Any]) -> list[str]:
        """Events pushed into the session: supervisor decisions, card Undo, machine picked."""
        kind = message.get("type")
        if kind == "photo":
            return self._photo(message.get("reading") or {})
        if kind == "call_start":  # phone channel (K15)
            self.state.language = message.get("language") or self.state.language
            return [self.t("greeting")]
        if kind == "fallback":
            self.state.language = message.get("language") or self.state.language
            return [self.t("fallback")]
        if kind == "machine":
            self.state.machine_id = message.get("machine_id") or self.state.machine_id
            return []
        if kind == "undo_done":
            res = message.get("result") or {}
            if not res.get("ok", True):
                return [self.t("error", what=res.get("error", ""))]
            if message.get("action_id") in (self.state.pending_action, self.state.last_action):
                self.state.pending_action = None
            return [self.t("undone", what=res.get("message", ""))]
        if kind != "approval_decided":
            return []
        ap = message.get("approval") or {}
        by = ap.get("decided_by") or "Supervisor"
        note = self.t("note", note=ap["note"]) if ap.get("note") else ""
        if ap.get("status") == "approved":
            result = message.get("result") or {}
            bits = []
            if result.get("work_order"):
                bits.append(self.t("wo_created", wo=result["work_order"]))
            if result.get("reserved"):
                parts = ", ".join(p["part_id"] for p in result["reserved"])
                bits.append(self.t("reserved", parts=parts))
            what = (", ".join(bits) + ".") if bits else ""
            self.state.last_action = ap.get("action_id")
            return [self.t("approved", by=by, what=what, note=note)]
        return [self.t("rejected", by=by, note=note)]
