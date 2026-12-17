"""Offline caption hooks for the optional Squad game profile."""
import re
from dataclasses import dataclass
from functools import lru_cache

import squad_rules as rules

_JOINED_ARTICLE = re.compile(
    r"\b((?i:is|was) (?i:it|that|this) (?i:an?) (?:LAV|APC|BMP|IFV|ASLAV) (?i:or) )A(BTR)(?=[.?!]*$)")
_GLOSSARY = [(re.compile(pattern, re.I), replacement) for pattern, replacement in rules.GLOSSARY]
_OWNED_UNIT = re.compile(r"(?<![가-힣])(?P<owner>내|제|나의|우리|저희|너희|너의|당신의|네|그들의|다른)\s*부대"
                         r"(?P<particle>에게|에는|에서|까지|부터|보다|처럼|는|가|를|와|로|의|에|도|만)?(?![가-힣A-Za-z0-9])")

_MAP_CUE = re.compile(r"\b(?:on|map\s*[:=]|map\s+is|playing\s+on)\s*$", re.I)
_LABEL_CUE = re.compile(r"\b(?:at|near|from|selected|choose|label(?:led)?|objective(?:\s+is)?|map shows)\s+$", re.I)
_LABEL_END = re.compile(r"\s*(?:$|[,.!?;:]|\b(?:on|in|and|or|today|again|now)\b)", re.I)
_ROLE_CUE = re.compile(r"\b(?:play(?:ing)?(?:\s+as)?|pick(?:ed)?|select(?:ed)?|call)\s+(?:the\s+)?hat\b"
                       r"|\bhat\s+(?:kit|role|slot)\b", re.I)
_CLOTHING = re.compile(r"\b(?:wear(?:s|ing)?|wore|brim|knitted|baseball|sun\s+hat|hat\s+(?:shop|size))\b", re.I)


def _role_mentions(text):
    mentions = list(rules.HAT_SOURCE.finditer(text))
    if not mentions or _CLOTHING.search(text):
        return ()
    cues = [m.span() for m in _ROLE_CUE.finditer(text)]
    for mention in mentions:
        word = mention[0]
        if word.casefold() in ("hat", "hats") and word not in ("HAT", "HATs", "HATS"):
            if not any(left <= mention.start() and mention.end() <= right for left, right in cues):
                return ()
    return mentions


@lru_cache(maxsize=128)
def _name_pattern(names):
    alternatives = "|".join(re.escape(n).replace(r"\ ", r"\s+").replace("'", "['’]")
                            for n in sorted(names, key=lambda name: (-len(name), name)))
    return re.compile(r"(?<![\w-])(?:" + alternatives + r")(?![\w-])", re.I)


@lru_cache(maxsize=128)
def _labels(map_name, mode):
    modes = rules.MAP_MODES[map_name]
    indices = modes.get(mode, ()) if mode is not None else {i for layer in modes.values() for i in layer}
    return tuple(sorted({rules.MAP_LABELS[i] for i in indices}))


def _lookup_key(name):
    return " ".join(name.casefold().replace("’", "'").split())


@lru_cache(maxsize=128)
def _spellings(names):
    return {_lookup_key(name): name for name in names}


@dataclass(frozen=True)
class _Term:
    token: str
    target: str
    consonant: bool | None


class _ProtectedText(str):
    """String accepted by SentencePiece, carrying this utterance's restoration data."""

    def __new__(cls, encoded, original, terms):
        value = super().__new__(cls, encoded)
        value.original = original
        value.terms = tuple(terms)
        return value


def _restore_terms(text, terms):
    # A marker joined to another Latin word is not an intact name slot.
    intact = re.findall(r"(?<![A-Za-z0-9_])ZXQ[A-Z]+Z(?![A-Za-z0-9_])", text, re.I)
    if sorted(token.upper() for token in intact) != sorted(term.token for term in terms):
        raise ValueError("Invalid protected term")
    # NLLB uses the marker's pronunciation for Korean particles. 터미널 ends
    # in ㄹ, which takes 을/은/이/과 but 로. The source's boolean hint cannot express this.
    for term in terms:
        if term.target.rsplit(maxsplit=1)[-1].casefold() == "terminal":
            def terminal_particle(match):
                suffix = match[1]
                for final, vowel in rules.PARTICLE_PAIRS:
                    if suffix in (final, vowel):
                        return term.token + ("로" if final == "으로" else final)
                return match[0]
            text = re.sub(term.token + "(" + rules.PARTICLE.pattern + ")", terminal_particle, text, flags=re.I)
    return rules.restore_radio_terms(text, terms)


def _protect_terms(text, map_name, mode):
    if "zxq" in text.casefold():
        return text
    maps = tuple(rules.MAP_MODES)
    spans = [(m.start(), m.end(), "HAT") for m in _role_mentions(text)]
    mentioned = set()
    for match in _name_pattern(maps).finditer(text):
        if _MAP_CUE.search(text[:match.start()]):
            name = _spellings(maps)[_lookup_key(match[0])]
            spans.append((match.start(), match.end(), name))
            mentioned.add(name)
    if len(mentioned) == 1:
        named_map = next(iter(mentioned))
        if named_map != map_name:
            mode = None
        map_name = named_map
    scoped = map_name in rules.MAP_MODES and len(mentioned) <= 1
    names = _labels(map_name, mode) if scoped else ()
    if map_name is None and mode is None:
        names = rules.MAP_LABELS
    if names and len(mentioned) <= 1:
        for match in _name_pattern(names).finditer(text):
            label = _spellings(names)[_lookup_key(match[0])]
            if not (_LABEL_CUE.search(text[:match.start()]) and _LABEL_END.match(text, match.end())):
                continue
            if not scoped and (match[0] != label or (len(label.split()) == 1 and label != "Hilltop")):
                continue
            spans.append((match.start(), match.end(), label))
    if not spans:
        return text
    parts, terms, end = [], [], 0
    for start, stop, label in sorted(spans):
        if start < end:
            continue
        # Never reuse a marker within a caption.
        if len(terms) == 26:
            return text
        token = "ZXQ" + chr(ord("A") + len(terms)) + "Z"
        terms.append(_Term(token, label, True if label == "HAT" else rules.objective_consonant(label)))
        parts.extend((text[end:start], token))
        end = stop
    return _ProtectedText("".join(parts) + text[end:], text, terms)


def _correct_owned_unit(english, korean):
    if korean.count("부대") != 1 or "팀" in korean or "분대" in korean:
        return korean
    source = rules.OWNED_SQUAD.search(english)
    target = _OWNED_UNIT.search(korean)
    if (not source or not target or target["owner"] not in rules.SQUAD_OWNERS[source[1].lower()]
            or len(re.findall(r"\bsquads?\b", english, re.I)) != 1 or rules.SQUAD_COMPOUND.search(english)
            or re.search(r"\b(?:teams?|crews?|units?|battalions?|brigades?|regiments?)\b", english, re.I)):
        return korean
    # 부대 and 분대 take the same particles.
    label = target["owner"] + " 분대" + (target["particle"] or "")
    return korean[:target.start()] + label + korean[target.end():]


@dataclass(frozen=True)
class CaptionInput:
    model_text: str
    direct_translation: str | None = None
    verified_prefix: str | None = None


@dataclass(frozen=True)
class CaptionOutput:
    text: str
    warnings: tuple[str, ...] = ()


def prepare(text: str, source: str, target: str, *, squad: bool, map_name: str | None = None,
            mode: str | None = None, audio_seconds: float = 0.0, verify_first_half=None) -> CaptionInput | None:
    """Return None for a filtered cue. Keep the supplied transcript for original-text display."""
    if not squad or (source, target) != ("en", "ko"):
        return CaptionInput(text)
    if rules.english_caption_filter(text):
        return None
    verified = None
    if rules.repetitive_speech(text):
        prefix = rules.repeated_tail_prefix(text)
        if not prefix or verify_first_half is None or audio_seconds < 2:
            return None
        # The optional consumer callback re-transcribes the first half once.
        # None means no usable decode (including a handled inference error).
        retry = verify_first_half()
        if not retry:
            return None
        recovered, tokens = retry
        expected_words = re.findall(r"[^\W_]+", prefix.casefold())
        recovered_words = re.findall(r"[^\W_]+", recovered.casefold())
        if (not 0 < tokens < 128 or expected_words != recovered_words
                or rules.exceeds_speech_word_limit(recovered, audio_seconds / 2)):
            return None
        text = verified = recovered.strip()
    # In vehicle-choice questions, recover the article merged into the final acronym.
    text = _JOINED_ARTICLE.sub(r"\1a \2", text)
    for pattern, replacement in _GLOSSARY:
        text = pattern.sub(replacement, text)
    direct = rules.acknowledgement(text)
    mic = rules.HOT_MIC_CALL.fullmatch(text.strip().rstrip(".!").rstrip())
    if mic and (mic["squad"] or not mic["address"]):
        label = f"{rules.english_number(mic['address'])}분대, " if mic["squad"] else ""
        direct = label + "마이크가 계속 켜져 있어요."
    model_text = rules.HOT_MIC_CALL.sub(rules.expand_hot_mic, text)
    return CaptionInput(_protect_terms(model_text, map_name, mode) if direct is None else model_text, direct,
                        verified)


def finish(model_text: str, translated: str, source: str, target: str, *, squad: bool) -> CaptionOutput:
    """Call only after a successful decode. Warnings preserve the translated text."""
    if not squad:
        return CaptionOutput(translated)
    if (source, target) == ("ko", "en"):
        corrected, _ = rules.correct_numbered_squads(translated, model_text)
        return CaptionOutput(corrected, tuple(rules.quantity_issues(model_text, corrected)))
    if (source, target) != ("en", "ko"):
        return CaptionOutput(translated)
    if isinstance(model_text, _ProtectedText):
        try:
            translated = _restore_terms(translated, model_text.terms)
        except ValueError:
            return CaptionOutput("용어 복원 실패 · " + model_text.original, ("용어 복원 실패",))
        model_text = model_text.original
    corrected, _ = rules.correct_korean_numbered_squads(translated, model_text)
    # Bare lowercase hat is ambiguous. Require role context or an explicit abbreviation.
    if _role_mentions(model_text):
        corrected, _ = rules.correct_hat_translation(corrected, model_text)
    corrected = rules.correct_owned_squad(model_text, corrected)
    corrected = _correct_owned_unit(model_text, corrected)
    corrected = rules.correct_unstated_dollars(model_text, corrected)
    warnings = rules.quantity_issues(model_text, corrected, reverse=True)
    if rules.reversed_location(model_text, corrected):
        warnings.append("상대 위치 방향 반전")
    if rules.swapped_access_states(model_text, corrected):
        warnings.append("도로·다리 개방 상태 뒤바뀜")
    negatives = rules.EN_NEGATIVE.findall(rules.EN_REPEATED_NO.sub("no", model_text))
    if len(negatives) > rules.enko_negative_count(corrected) and not rules.spoken_negations_accounted_for(model_text, corrected):
        warnings.append("부정/금지 표현 누락 의심")
    if rules.EN_UNCERTAIN.search(model_text):
        if not (rules.KO_UNCERTAIN.search(corrected) or rules.KO_MODAL_EQUIVALENT.search(corrected)
                or re.search(r"모르|지도\s*(?:몰라|모른|모릅|모를)", corrected)):
            warnings.append("추측/불확실성 표현 누락 의심")
        if not rules.EN_CERTAIN.search(model_text) and rules.KO_CERTAIN.search(corrected):
            warnings.append("추측이 단정으로 강화된 의심")
    if rules.swapped_vehicle_counts(model_text, corrected):
        warnings.append("차종별 대수 뒤바뀜")
    if rules.translation_commentary(model_text, corrected):
        warnings.append("번역 설명 문구 혼입")
    return CaptionOutput(corrected, tuple(warnings))
