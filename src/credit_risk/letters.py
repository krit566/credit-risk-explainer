"""'Why was I declined?' letters in English and Hindi.

The model decides. SHAP and the counterfactual decide *what* the letter says.
The LLM only turns those facts into a polite, readable letter. Then `check_letter`
verifies the LLM did not invent numbers or mention protected attributes. If there is
no API key, the call fails or the check fails, a fixed template is used instead,
so a letter is always produced and always grounded in the facts.
"""
import os
import re

from .explain import BILLS, MONTH_OF, PAY_STATUS, PAYMENTS, describe

MODEL = os.environ.get("CRX_LLM_MODEL", "claude-opus-5-5")

MONTH_HI = {"September": "सितंबर", "August": "अगस्त", "July": "जुलाई", "June": "जून",
            "May": "मई", "April": "अप्रैल"}

# Words the letter must never contain: the decision may not rest on these.
BANNED = {
    "en": ["age", "aged", "gender", "male", "female", "sex", "married", "marital",
           "education", "university", "graduate", "religion", "caste"],
    "hi": ["उम्र", "आयु", "लिंग", "पुरुष", "महिला", "विवाह", "शादी", "अविवाहित", "शिक्षा",
           "धर्म", "जाति"],
}
# The fairness sentence in the template names these on purpose, so it is allowed once
FAIRNESS_LINE = {
    "en": "Your age, gender, education and marital status were not used in this decision.",
    "hi": "इस निर्णय में आपकी आयु, लिंग, शिक्षा और वैवाहिक स्थिति का उपयोग नहीं किया गया।",
}


def describe_hi(feature: str, value: float) -> str:
    pct = f"{value:.0%}"
    if feature in PAY_STATUS:
        m = MONTH_HI[MONTH_OF[feature]]
        if value >= 1:
            return f"आपका {m} का भुगतान {int(value)} महीने देर से हुआ"
        if value == -1:
            return f"आपने {m} का पूरा बिल चुकाया"
        if value <= -2:
            return f"{m} में आपके कार्ड पर कोई खर्च नहीं हुआ"
        return f"{m} में आपने समय पर कम से कम न्यूनतम राशि चुकाई"
    if feature == "MAX_DELAY":
        return f"पिछले 6 महीनों में आपकी सबसे लंबी भुगतान देरी {int(value)} महीने की थी"
    if feature == "MONTHS_LATE":
        return f"पिछले 6 में से {int(value)} महीनों में आपने देर से भुगतान किया"
    if feature == "UTIL_1":
        return f"सितंबर में आपका बिल आपकी क्रेडिट सीमा का {pct} था"
    if feature == "UTIL_AVG":
        return f"6 महीनों में आपके बिल औसतन आपकी क्रेडिट सीमा का {pct} रहे"
    if feature == "PAY_RATIO_1":
        return f"सितंबर में आपने पिछले बिल का केवल {pct} चुकाया"
    if feature == "PAY_RATIO_AVG":
        return f"औसतन आपने हर बिल का {pct} चुकाया"
    if feature == "LIMIT_BAL":
        return f"आपकी क्रेडिट सीमा NT${value:,.0f} है"
    if feature in BILLS:
        return f"आपका {MONTH_HI[MONTH_OF[feature]]} का बिल NT${value:,.0f} था"
    if feature in PAYMENTS:
        return f"आपने {MONTH_HI[MONTH_OF[feature]]} में NT${value:,.0f} का भुगतान किया"
    return describe(feature, value)


def steps_hi(actions: dict, raw) -> list[str]:
    out = []
    if actions.get("on_time_months"):
        out.append(f"अगले {actions['on_time_months']} महीनों तक समय पर कम से कम न्यूनतम राशि चुकाएँ, फिर दोबारा आवेदन करें")
    if actions.get("bring_current"):
        out.append("बकाया राशि चुकाकर अपना खाता अद्यतन करें")
    if actions.get("cut_balance"):
        target = raw["BILL_AMT1"] * (1 - actions["cut_balance"])
        out.append(f"अपना बकाया {actions['cut_balance']:.0%} कम करें (लगभग NT${target:,.0f} तक)")
    if actions.get("pay_more"):
        amt = actions["pay_more"] * max(raw["BILL_AMT2"], 0)
        out.append(f"हर महीने अपने बिल का कम से कम {actions['pay_more']:.0%} चुकाएँ (लगभग NT${amt:,.0f})")
    return out


def build_facts(reasons: list[dict], cf: dict | None, raw, lang: str) -> dict:
    """Everything the letter is allowed to say, already worded in the right language."""
    if lang == "hi":
        reason_lines = [describe_hi(r["feature"], r["value"]) for r in reasons]
        steps = steps_hi(cf["actions"], raw) if cf else []
    else:
        reason_lines = [r["text"] for r in reasons]
        steps = cf["steps"] if cf else []
    return {"lang": lang, "reasons": reason_lines, "steps": steps}


# ---------- template (always available) ----------
def template_letter(facts: dict) -> str:
    if facts["lang"] == "hi":
        lines = ["प्रिय आवेदक,", "",
                 "आवेदन करने के लिए धन्यवाद। आपके खाते की समीक्षा के बाद, हम अभी आपका आवेदन स्वीकार नहीं कर पा रहे हैं।",
                 "", "मुख्य कारण:"]
        lines += [f"{i}. {r}" for i, r in enumerate(facts["reasons"], 1)]
        if facts["steps"]:
            lines += ["", "निर्णय बदलने के लिए आप ये कदम उठा सकते हैं:"] + [f"- {s}" for s in facts["steps"]]
        lines += ["", "यह निर्णय केवल आपके भुगतान इतिहास और खाते की शेष राशि के आधार पर लिया गया है। " + FAIRNESS_LINE["hi"],
                  "आप 30 दिनों के भीतर इस पत्र का उत्तर देकर किसी व्यक्ति द्वारा समीक्षा का अनुरोध कर सकते हैं।",
                  "", "सादर,", "क्रेडिट टीम"]
    else:
        lines = ["Dear Applicant,", "",
                 "Thank you for applying. After reviewing your account, we are unable to approve your "
                 "application at this time.", "", "The main reasons were:"]
        lines += [f"{i}. {r}" for i, r in enumerate(facts["reasons"], 1)]
        if facts["steps"]:
            lines += ["", "What could change the decision:"] + [f"- {s}" for s in facts["steps"]]
        lines += ["", "This decision was based only on your repayment history and account balances. "
                  + FAIRNESS_LINE["en"],
                  "You can ask for a review by a person by replying to this letter within 30 days.",
                  "", "Sincerely,", "Credit Team"]
    return "\n".join(lines)


# ---------- LLM ----------
SYSTEM = """You write short, respectful credit decline letters for a bank.
Rules:
- Use ONLY the reasons and steps given. Do not add reasons, numbers, amounts or dates.
- Keep every number exactly as written in the facts.
- Never mention or hint at age, gender, sex, marital status, education, religion or caste,
  except the one fixed sentence about them that you are given.
- Plain language a customer with no finance background understands. Under 200 words.
- Write in {language}. Address the reader as "Dear Applicant" (or "प्रिय आवेदक" in Hindi).
- End with the sentence about asking for a review by a person within 30 days, and sign off "Credit Team"
  (or "क्रेडिट टीम" in Hindi).
Return only the letter text."""


def llm_letter(facts: dict, model: str = MODEL) -> str:
    import anthropic  # imported here so the rest of the project works without it

    language = "Hindi (Devanagari script)" if facts["lang"] == "hi" else "English"
    user = (
        "Reasons for the decline:\n" + "\n".join(f"- {r}" for r in facts["reasons"])
        + "\n\nSteps that would change the decision:\n"
        + ("\n".join(f"- {s}" for s in facts["steps"]) or "- (none found)")
        + f"\n\nFixed sentence to include word for word:\n{FAIRNESS_LINE[facts['lang']]}"
    )
    client = anthropic.Anthropic()
    response = client.beta.messages.create(
        model=model,
        max_tokens=2000,
        system=SYSTEM.format(language=language),
        output_config={"effort": "low"},
        # if the main model declines to answer, the API retries on a fallback model
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": user}],
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("model declined to write the letter")
    return "".join(b.text for b in response.content if b.type == "text").strip()


# ---------- guardrail ----------
def _numbers(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*(?:\.\d+)?", text)}


def check_letter(letter: str, facts: dict) -> list[str]:
    """Return a list of problems. Empty list = the letter is safe to send."""
    problems = []
    lang = facts["lang"]
    body = letter.replace(FAIRNESS_LINE[lang], "")
    lowered = body.lower()
    for w in BANNED[lang]:
        pattern = rf"\b{re.escape(w)}\b" if lang == "en" else re.escape(w)
        if re.search(pattern, lowered):
            problems.append(f"mentions protected attribute: '{w}'")
    # list numbering (1. 2. 3.), "30 days" and "6 months" are fine
    allowed = _numbers(" ".join(facts["reasons"] + facts["steps"])) | {"30", "6"} | {str(i) for i in range(1, 6)}
    invented = _numbers(body) - allowed
    if invented:
        problems.append(f"numbers not in the facts: {sorted(invented)}")
    return problems


def write_letter(facts: dict, use_llm: bool = True) -> dict:
    """Try the LLM, check it, fall back to the template. Says which one was used and why."""
    if use_llm:
        try:
            letter = llm_letter(facts)
            problems = check_letter(letter, facts)
            if not problems:
                return {"letter": letter, "source": "llm", "problems": []}
            note = "LLM letter failed the check: " + "; ".join(problems)
        except Exception as e:  # no key, no network, refusal: never block the letter
            if "authentication" in str(e).lower():
                note = "no Anthropic API key set, so the template was used"
            else:
                note = f"LLM unavailable ({type(e).__name__}: {str(e)[:80]})"
    else:
        note = "LLM switched off"
    letter = template_letter(facts)
    return {"letter": letter, "source": "template", "problems": check_letter(letter, facts), "note": note}
