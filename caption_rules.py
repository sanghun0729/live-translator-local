"""Offline caption hooks for the optional Squad game profile."""
import re
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache

import squad_rules as rules

_GLOSSARY = [(re.compile(pattern, re.I), replacement) for pattern, replacement in rules.GLOSSARY]
_OWNED_UNIT = re.compile(r"(?<![가-힣])(?P<owner>내|제|나의|우리|저희|너희|너의|당신의|네|그들의|다른)\s*(?P<unit>부대|스쿼드)"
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


class _ProtectedText(str):
    """String accepted by SentencePiece, carrying this utterance's restoration data."""

    def __new__(cls, encoded, original, terms, selection, suffix=None):
        value = super().__new__(cls, encoded)
        value.original = original
        value.terms = tuple(terms)
        value.selection = selection
        value.suffix = suffix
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


def _local_spans(text, map_name, mode):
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
    for start, stop, label in spans:
        yield start, stop, label, True if label == "HAT" else rules.objective_consonant(label)


def _selection(map_name, mode):
    if mode is not None and mode in rules.MAP_MODES.get(map_name, {}):
        return map_name, mode, ()
    return None


@contextmanager
def _scope(selection):
    token = rules.GAME_SELECTION.set(selection)
    try:
        yield
    finally:
        rules.GAME_SELECTION.reset(token)


def radio_recheck(text, map_name=None, mode=None):
    with _scope(_selection(map_name, mode)):
        return rules._radio_recheck_beams(text)


def confirmed_radio(text, alternate):
    return rules._confirmed_radio_text(text, alternate)


def _correct_owned_unit(english, korean):
    if korean.count("부대") + korean.count("스쿼드") != 1 or "팀" in korean or "분대" in korean:
        return korean
    source = rules.OWNED_SQUAD.search(english)
    target = _OWNED_UNIT.search(korean)
    if (not source or not target or target["owner"] not in rules.SQUAD_OWNERS[source[1].lower()]
            or len(re.findall(r"\bsquads?\b", english, re.I)) != 1 or rules.SQUAD_COMPOUND.search(english)
            or re.search(r"\b(?:teams?|crews?|units?|battalions?|brigades?|regiments?)\b", english, re.I)):
        return korean
    if target["unit"] == "스쿼드" and (not rules.GAME_SELECTION.get() or rules.SQUAD_OTHER_CONTEXT.search(english)):
        return korean
    # 부대, 스쿼드 and 분대 take the same particles.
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


def _local_call(text):
    # Short, complete calls that both CPU models mistranslate even with term slots.
    if re.fullmatch(r"I need a medic[.!]*", text, re.I):
        return "의무병이 필요해요."
    if match := re.fullmatch(r"(BTR|BMP|LAV|APC)(?: is)? down[.!]*", text, re.I):
        return match[1].upper() + " 무력화."
    if match := re.fullmatch(r"We found an enemy (HAB|FOB)[.!]*", text, re.I):
        return "적 " + match[1].upper() + " 발견."
    if not rules.GAME_SELECTION.get():
        return None
    # A false start has one number. A repeated numbered address has two.
    body = text.rstrip(".!?")
    lead = rules.BARE_SQUAD_PREFIX.match(body)
    calls = body[lead.end():] if lead else body
    parts = re.split(r",\s*", calls)
    if len(parts) != (1 if lead else 2):
        return None
    numbers = []
    for part in parts:
        call = rules.EN_SQUAD.fullmatch(part)
        if not call or call["number"].startswith("0"):
            return None
        number = rules.english_number(call["number"])
        if not isinstance(number, int) or not 1 <= number <= 99:
            return None
        numbers.append(f"{number}분대")
    return ", ".join(numbers) + text[len(body):]


def _radio_korean(source):
    # "로지 마크" contains "지 마", which otherwise looks like a prohibition.
    return re.sub(r"(?<![가-힣])로지(?=\s*마크)", "보급차", source)


def prepare(text: str, source: str, target: str, *, squad: bool, map_name: str | None = None,
            mode: str | None = None, audio_seconds: float = 0.0, verify_first_half=None) -> CaptionInput | None:
    """Return None for a filtered cue. Keep the supplied transcript for original-text display."""
    if squad and (source, target) == ("ko", "en"):
        direct = rules.short_radio_call(text, "ko")
        if direct is None:
            normalized = _radio_korean(text)
            phrase = rules.direct(normalized)
            if phrase and not rules.quality_issues(normalized, phrase):
                direct = phrase
        prepared = text if direct else rules.prepare_source(text)
        if prepared != text:
            prepared = _ProtectedText(prepared, text, (), None)
        return CaptionInput(prepared, direct)
    if not squad or (source, target) != ("en", "ko"):
        return CaptionInput(text)
    if rules.english_caption_filter(text) or rules.caliber_only_repetition(text):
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
        expected_words = rules.confirmation_tokens(prefix)
        recovered_words = rules.confirmation_tokens(recovered)
        if (not 0 < tokens < 128 or expected_words != recovered_words
                or rules.exceeds_speech_word_limit(recovered, audio_seconds / 2)):
            return None
        text = verified = recovered.strip()
    text = rules.separate_radio_article(text)
    for pattern, replacement in _GLOSSARY:
        text = pattern.sub(replacement, text)
    selection = _selection(map_name, mode)
    with _scope(selection):
        direct = (rules.short_radio_call(text, "en") or rules.acknowledgement(text)
                  or rules.standalone_radio_translation(text)
                  or rules.translate_english_50_cal_vehicle_hit(text) or _local_call(text.strip()))
        mic = rules.HOT_MIC_CALL.fullmatch(text.strip().rstrip(".!").rstrip())
        if mic and (mic["squad"] or not mic["address"]):
            label = f"{rules.english_number(mic['address'])}분대, " if mic["squad"] else ""
            direct = label + "마이크가 계속 켜져 있어요."
        if direct is not None:
            return CaptionInput(rules.HOT_MIC_CALL.sub(rules.expand_hot_mic, text), direct, verified)
        # A full HAB/rally report can follow an unrelated offer. Translate only
        # the offer, keeping all placeholders and the suffix local to this cue.
        prefix, suffix = text, None
        if pair := rules.split_building_report(text):
            suffix = rules.standalone_radio_translation(pair[1])
            if suffix:
                prefix = pair[0]
        encoded, terms = rules.prepare_radio_source(
            prefix, local_spans=lambda rewritten: _local_spans(rewritten, map_name, mode))
        if terms or encoded != text or selection:
            encoded = _ProtectedText(encoded, text, terms, selection, suffix)
        return CaptionInput(encoded, None, verified)


_WARNING_LABELS = {
    "기준 위치와 반대 방위로 번역됨": "상대 위치 방향 반전",
    "도로와 다리의 개방 상태 대응 불일치": "도로·다리 개방 상태 뒤바뀜",
    "차량 종류별 대수 대응 불일치": "차종별 대수 뒤바뀜",
    "번역문 대신 설명문이 출력된 의심": "번역 설명 문구 혼입",
}


def finish(model_text: str, translated: str, source: str, target: str, *, squad: bool) -> CaptionOutput:
    """Keep the original transcript and map scope paired with this decode."""
    if not squad:
        return CaptionOutput(translated)
    if (source, target) == ("ko", "en"):
        model_text = _radio_korean(getattr(model_text, "original", model_text))
        corrected = rules.correct_reverse_radio_meaning(model_text, translated)
        corrected = rules.polish(model_text, corrected)
        corrected, _ = rules.correct_numbered_squads(corrected, model_text)
        issues = rules.quality_issues(model_text, corrected)
        if re.search(r"발견하면|발견한다면", model_text) and not re.search(r"\b(if|when)\b", corrected, re.I):
            issues.append("발견 조건 누락 의심")
        return CaptionOutput(corrected, tuple(dict.fromkeys(issues)))
    if (source, target) != ("en", "ko"):
        return CaptionOutput(translated)
    with _scope(getattr(model_text, "selection", None)):
        return _finish_english(model_text, translated)


def _finish_english(model_text, translated):
    if isinstance(model_text, _ProtectedText):
        if model_text.terms:
            try:
                translated = _restore_terms(translated, model_text.terms)
            except ValueError:
                return CaptionOutput("용어 복원 실패 · " + model_text.original, ("용어 복원 실패",))
        if model_text.suffix:
            translated = translated.rstrip()
            separator = " " if translated.endswith((".", "!", "?")) else ". "
            translated += separator + model_text.suffix
        model_text = model_text.original
    corrected = rules.correct_owned_squad(model_text, translated)
    corrected = rules.correct_squad_echelon(model_text, corrected)
    corrected = rules.correct_squad_call(model_text, corrected)
    corrected = _correct_owned_unit(model_text, corrected)
    corrected = rules.correct_unstated_dollars(model_text, corrected)
    corrected, _ = rules.correct_korean_numbered_squads(corrected, model_text)
    roles = _role_mentions(model_text)
    if roles:
        corrected, _ = rules.correct_hat_translation(corrected, model_text)
    issues = rules.english_to_korean_issues(model_text, corrected)
    warnings = dict.fromkeys(_WARNING_LABELS.get(w, w) for w in issues if roles or w != "HAT 용어 누락")
    return CaptionOutput(corrected, tuple(warnings))
