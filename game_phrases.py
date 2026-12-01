"""English-to-Korean game caption phrasing used with the pinned Squad rules."""
import re


# Only consult a glossary-prompted second decode for this specific ambiguity.
ASR_CONTEXT = "Multiplayer game commentary. Players, respawns, capture points, capping, objectives, and the scoreboard."
OBJECT = r"(?:(?:this|that|the|our|their|an?)\s+)?(?:objective|capture point|control point|flag)\b"
LITERAL_TAIL = r"(?!\s+(?:from|out|off|into|by|at|lens|lenses)\b)"
HEARD_CUT = re.compile(r"\b(?:cut|cuts|cutting)\s+(" + OBJECT + ")" + LITERAL_TAIL, re.I)
CAPTURE = re.compile(r"\b(cap|caps|capped|capping|capture|captures|captured|capturing)\s+(" + OBJECT + ")" + LITERAL_TAIL, re.I)
VERBS = {"cap":"capture", "caps":"captures", "capped":"captured", "capping":"capturing"}
NUMBERS = dict(zip("one two three four five six seven eight nine ten".split(), map(str, range(1, 11))))
IDIOM = re.compile(r"(?:(?:this|it|that)(?:\s+(?:is|was)|['’]s)\s+)?all[\s-]+(or[\s-]+)?nothing[.!]?", re.I)
NO_ALTERNATIVE = re.compile(r"\bno (?:plan b|backup plan|back.up plan|alternative)\b", re.I)
SPLASH = re.compile(r"\b(?:a\s+)?splash damage\b", re.I)


def words(text):
    return [NUMBERS.get(w, w) for w in re.findall(r"[a-z0-9']+", text.lower())]


def confirmed_capture(text, retry):
    """Change the verb only when its object and surrounding words agree in both decodes."""
    heard = list(HEARD_CUT.finditer(text))
    verified = list(CAPTURE.finditer(retry))
    if len(heard) != 1 or len(verified) != 1:
        return text
    a, b = heard[0], verified[0]
    before, after = words(text[:a.start()]), words(text[a.end():])
    determiner = r"^(?:this|that|the|our|their|an?)\s+"
    original_object = re.sub(determiner, "", a[1].lower())
    retry_object = re.sub(determiner, "", b[2].lower())
    retry_before = words(retry[:b.start()])
    # A leading discourse marker may fall just outside an audio segment.
    if min(len(before), len(retry_before)) >= 4:
        before = before[1:] if before[0] in ("so", "well") else before
        retry_before = retry_before[1:] if retry_before[0] in ("so", "well") else retry_before
    if (len(before) + len(after) < 3 or original_object != retry_object
            or before != retry_before or after != words(retry[b.end():])):
        return text
    return text[:a.start()] + b[1] + " " + a[1] + text[a.end():]


def model_english(text):
    def captured(m):
        verb = m[1].lower()
        obj = re.sub(r"\bobjective\b", "control point", m[2], flags=re.I)
        return VERBS.get(verb, verb) + " " + obj
    text = CAPTURE.sub(captured, text)
    text = re.sub(r"\bmake it to ((?:the|this|that|our|their) )objective\b",
                  r"reach \1control point", text, flags=re.I)
    if re.search(r"\b(?:control point|objective)\b", text, re.I):
        text = re.sub(r"\b(enemy|team) kept holding ((?:the|this|that) (?:concrete )?wall)\b",
                      r"\1 kept defending \2", text, flags=re.I)
    text = re.sub(r"\b(?:go|get) for (?:a\s+)?splash damage\b", "cause area damage", text, flags=re.I)
    return SPLASH.sub("area damage", text)


def parts(text):
    # Preserve the upstream string subclass: its marker-to-name map belongs to
    # the whole utterance. Do not divide abbreviations, initials or decimals.
    if type(text) is not str:
        return [text]
    return [s.strip() for s in re.split(
        r"(?<=[!?])\s+|(?<!\b[A-Za-z]\.)(?<!\bMr\.)(?<!\bDr\.)(?<!\bMrs\.)(?<=\.)\s+"
        r"|(?<=\bplan [a-z]\.)\s+|[,;]\s+(?=(?:this|it|that)(?:\s+(?:is|was)|['’]s)\s+all[\s-]+(?:or[\s-]+)?nothing\b)",
        text, flags=re.I) if s.strip()]


def direct_idiom(part, context):
    match = IDIOM.fullmatch(part)
    if not match or (not match[1] and not NO_ALTERNATIVE.search(context)):
        return None
    return "모 아니면 도였어요." if re.search(r"\bwas\b", part, re.I) else "모 아니면 도예요."


def korean_terms(source, text):
    if re.search(r"\bplan b\b", source, re.I):
        text = re.sub(r"(?:B\s*계획|계획\s*B)", "플랜 B", text)
        particles = {"은": "는", "을": "를", "과": "와", "으로": "로", "이": "가"}
        text = re.sub(r"플랜 B(은|을|과|으로|이(?=\s|[.,!?]|$))",
                      lambda match: "플랜 B" + particles[match[1]], text)
    if SPLASH.search(source):
        text = re.sub(r"(?:지역|영역|범위)\s*(?:효과\s*)?(?:손상|피해)", "범위 피해", text)
    if re.search(r"\bcontrol point\b", model_english(source), re.I):
        text = re.sub(r"통제\s*(?:지점|점)", "거점", text)
        text = text.replace("거점을 도달", "거점에 도달")
    return text


def missing_capture_purpose(source, translation):
    if not re.search(r"\b(?:objective|control point|flag)\b", source, re.I):
        return False
    if not re.search(r"\b(?:stop|prevent) (?:us|them) (?:from )?capping[.!?]?$", source, re.I):
        return False
    return not (re.search("점령|점유", translation) and re.search("막|저지|방지|못하게", translation))


def unreadable(text):
    return not text.strip() or any(symbol in text for symbol in ("⁇", "\ufffd", "<unk>"))
