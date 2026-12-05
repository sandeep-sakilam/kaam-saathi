"""Plant glossary: technician words in Hindi, Telugu and Tamil (any script) -> English terms.

Used to expand queries and passages with canonical English terms, so lexical search can
bridge languages for the core maintenance vocabulary. Gemini's own English rewrite
(`query_en`) and multilingual embeddings do the heavy lifting; the glossary is the
keyless fallback and a ranking signal. Maintained by the knowledge admin.
"""

from __future__ import annotations

from kaam_saathi.knowledge.text import normalise, tokenize

GLOSSARY: dict[str, tuple[str, ...]] = {
    "pump": ("पंप", "पम्प", "పంపు", "పంప్", "பம்ப்", "pamp", "pampu"),
    "seal": ("सील", "సీల్", "సీలు", "சீல்", "seel", "seal"),
    "leak": (
        "लीक",
        "రిసావ",
        "లీక్",
        "கசிவு",
        "லீக்",
        "leakage",
        "tapak",
        "tapakna",
        "kasivu",
        "kaarudhu",
    ),
    "vibration": (
        "कंपन",
        "वाइब्रेशन",
        "वाइब्रेट",
        "కంపనం",
        "వైబ్రేషన్",
        "அதிர்வு",
        "வைப்ரேஷன்",
        "hil",
        "hilna",
        "hil raha",
        "kampan",
        "vibrate",
        "vibrating",
        "adhirvu",
        "kampanam",
        "shaking",
        "thartharahat",
    ),
    "impeller": ("इम्पेलर", "इंपेलर", "ఇంపెల్లర్", "ఇంపెల్లర్", "இம்பெல்லர்", "impellar"),
    "bearing": ("बेयरिंग", "बियरिंग", "బేరింగ్", "பேரிங்", "bairing", "bering"),
    "alignment": ("अलाइनमेंट", "संरेखण", "అలైన్మెంట్", "அலைன்மென்ட்", "allignment", "alinement"),
    "noise": ("आवाज़", "आवाज", "శబ్దం", "சத்தம்", "awaaz", "aawaz", "sabdam", "satham", "sound"),
    "temperature": (
        "तापमान",
        "गरम",
        "गर्म",
        "ఉష్ణోగ్రత",
        "వేడి",
        "வெப்பநிலை",
        "சூடு",
        "garam",
        "garmi",
        "tapman",
        "vedi",
        "veedi",
        "soodu",
        "hot",
        "overheat",
        "heating",
    ),
    "oil": ("तेल", "ఆయిల్", "నూనె", "எண்ணெய்", "ஆயில்", "tel", "nune", "ennai"),
    "pressure": ("दबाव", "प्रेशर", "ప్రెషర్", "ఒత్తిడి", "அழுத்தம்", "பிரஷர்", "dabav", "dabaav", "pressur"),
    "belt": ("बेल्ट", "పట్టా", "బెల్ట్", "பெல்ட்", "patta"),
    "motor": ("मोटर", "మోటార్", "மோட்டார்", "motar"),
    "filter": ("फ़िल्टर", "फिल्टर", "ఫిల్టర్", "ஃபில்டர்", "filtar"),
    "compressor": ("कंप्रेसर", "కంప్రెసర్", "கம்ப்ரசர்", "kompressor"),
    "press": ("प्रेस", "ప్రెస్", "பிரஸ்"),
    "conveyor": ("कन्वेयर", "కన్వేయర్", "கன்வேயர்", "conveyer"),
    "lathe": ("लेथ", "లేత్", "லேத்"),
    "heater": ("हीटर", "హీటర్", "ஹீட்டர்"),
    "sensor": ("सेंसर", "సెన్సార్", "சென்சார்"),
    "grease": ("ग्रीस", "గ్రీజు", "గ్రీస్", "கிரீஸ்", "greese"),
    "clean": (
        "साफ",
        "सफाई",
        "सफ़ाई",
        "धोते",
        "धोना",
        "శుభ్రం",
        "క్లీన్",
        "சுத்தம்",
        "saaf",
        "safai",
        "subhram",
        "sutham",
    ),
    "replace": (
        "बदलना",
        "बदलो",
        "बदल",
        "మార్చు",
        "మార్చండి",
        "மாற்று",
        "badlo",
        "badalna",
        "marchu",
        "maathu",
        "change",
    ),
    "check": ("जांच", "जाँच", "चेक", "చెక్", "చూడండి", "சரிபார்", "செக்", "jaanch", "chudandi", "paarunga"),
    "stock": ("स्टॉक", "स्टोर", "స్టాక్", "ஸ்டாக்", "store", "available", "spare", "spares"),
    "safety": ("सुरक्षा", "భద్రత", "సేఫ్టీ", "பாதுகாப்பு", "suraksha", "bhadrata", "pathukappu"),
    "lockout": (
        "लॉकआउट",
        "लॉक",
        "ताला",
        "లాక్",
        "லாக்",
        "లాక్అవుట్",
        "லாக்அவுட்",
        "loto",
        "lock",
        "tagout",
        "isolation",
        "isolate",
    ),
    "error": ("एरर", "त्रुटि", "ఎర్రర్", "பிழை", "எரர்", "alarm", "code", "fault"),
    "cooler": ("कूलर", "కూలర్", "கூலர்", "radiator", "fins"),
    "coolant": ("कूलेंट", "కూలెంట్", "கூலன்ட்"),
    "water": ("पानी", "నీరు", "నీళ్ళు", "தண்ணீர்", "paani", "pani", "neeru", "thanni"),
    "valve": ("वाल्व", "వాల్వ్", "வால்வ்", "valv"),
    "tracking": ("ट्रैकिंग", "ట్రాకింగ్", "டிராக்கிங்", "misalignment", "side", "slip"),
    "thermocouple": ("थर्मोकपल", "థర్మోకపుల్", "தெர்மோகப்பிள்"),
    # English loanwords written in Indic script, common in technician speech and team wikis
    # (added after the K17 evaluation's cross-language misses).
    "chuck": ("चक", "చక్", "சக்", "chak"),
    "mechanical": ("मैकेनिकल", "మెకానికల్", "மெக்கானிக்கல்"),
    "handover": ("हैंडओवर", "హ్యాండోవర్", "ஹேண்ட்ஓவர்", "ஹேண்டோவர்"),
    "test": ("टेस्ट", "టెస్ట్", "டெஸ்ட்"),
    "spring": ("स्प्रिंग", "స్ప్రింగ్", "ஸ்பிரிங்", "ஸ்ப்ரிங்"),
    "bolt": ("बोल्ट", "బోల్ట్", "போல்ட்"),
    "turn": (
        "घुमाना",
        "घुमाओ",
        "ghumana",
        "ghumao",
        "tippali",
        "tippu",
        "thiruppanum",
        "thiruppu",
        "திருப்ப",
        "திருப்பணும்",
        "తిప్పాలి",
        "సుత్తు",
        "சுத்து",
    ),
    "floor": ("फ़र्श", "फर्श", "ఫ్లోర్", "தரை", "farsh"),
    "minutes": ("मिनट", "నిమిషాలు", "నిమిషాల", "நிமிஷம்", "நிமிடம்", "minute", "nimisham", "neram"),
    "staff": ("स्टाफ़", "स्टाफ", "స్టాఫ్", "ஸ்டாஃப்"),
}

_INDEX: dict[str, str] = {}
for _canon, _variants in GLOSSARY.items():
    _INDEX[_canon] = _canon
    for _v in _variants:
        for _tok in tokenize(_v):
            _INDEX.setdefault(_tok, _canon)

_INDIC_KEYS = sorted((k for k in _INDEX if not k.isascii() and len(k) >= 3), key=len, reverse=True)


def canonical_terms(text: str) -> list[str]:
    """English canonical terms for glossary words found in `text` (order kept, unique)."""
    seen: dict[str, None] = {}
    norm = normalise(text)
    for tok in tokenize(norm):
        canon = _INDEX.get(tok)
        if canon is None and not tok.isascii():
            # Prefix match for inflected Indic forms (e.g. "పంపులో" -> "పంపు").
            for key in _INDIC_KEYS:
                if tok.startswith(key):
                    canon = _INDEX[key]
                    break
        if canon:
            seen.setdefault(canon, None)
    return list(seen)


def expand(text: str) -> str:
    """`text` followed by its canonical English glossary terms."""
    terms = canonical_terms(text)
    return f"{text} {' '.join(terms)}" if terms else text
