"""Offline caption hooks for the optional Squad game profile."""
import re
from dataclasses import dataclass

import squad_rules as rules

_GLOSSARY = [(re.compile(pattern, re.I), replacement) for pattern, replacement in rules.GLOSSARY]
_OWNED_UNIT = re.compile(r"(?<![가-힣])(?P<owner>내|제|나의|우리|저희|너희|너의|당신의|네|그들의|다른)\s*부대"
                         r"(?P<particle>에게|에는|에서|까지|부터|보다|처럼|는|가|를|와|로|의|에|도|만)?(?![가-힣A-Za-z0-9])")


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


@dataclass(frozen=True)
class CaptionOutput:
    text: str
    warnings: tuple[str, ...] = ()


def prepare(text: str, source: str, target: str, *, squad: bool) -> CaptionInput | None:
    """Return None for a filtered cue. Keep the supplied transcript for original-text display."""
    if not squad or (source, target) != ("en", "ko"):
        return CaptionInput(text)
    if rules.english_caption_filter(text):
        return None
    if rules.repetitive_speech(text):
        return None
    for pattern, replacement in _GLOSSARY:
        text = pattern.sub(replacement, text)
    direct = rules.acknowledgement(text)
    mic = rules.HOT_MIC_CALL.fullmatch(text.strip().rstrip(".!").rstrip())
    if mic and (mic["squad"] or not mic["address"]):
        label = f"{rules.english_number(mic['address'])}분대, " if mic["squad"] else ""
        direct = label + "마이크가 계속 켜져 있어요."
    return CaptionInput(rules.HOT_MIC_CALL.sub(rules.expand_hot_mic, text), direct)


def finish(model_text: str, translated: str, source: str, target: str, *, squad: bool) -> CaptionOutput:
    """Call only after a successful decode. Warnings preserve the translated text."""
    if not squad:
        return CaptionOutput(translated)
    if (source, target) == ("ko", "en"):
        corrected, _ = rules.correct_numbered_squads(translated, model_text)
        return CaptionOutput(corrected, tuple(rules.quantity_issues(model_text, corrected)))
    if (source, target) != ("en", "ko"):
        return CaptionOutput(translated)
    corrected, _ = rules.correct_korean_numbered_squads(translated, model_text)
    corrected = rules.correct_owned_squad(model_text, corrected)
    corrected = _correct_owned_unit(model_text, corrected)
    corrected = rules.correct_unstated_dollars(model_text, corrected)
    warnings = rules.quantity_issues(model_text, corrected, reverse=True)
    if rules.swapped_vehicle_counts(model_text, corrected):
        warnings.append("차종별 대수 뒤바뀜")
    if rules.translation_commentary(model_text, corrected):
        warnings.append("번역 설명 문구 혼입")
    return CaptionOutput(corrected, tuple(warnings))
