"""Synthetic examples for the December Squad profile, without captured speech."""
from itertools import product
import unittest
from unittest.mock import Mock

import caption_rules
from engine import Engine
from radio.public_engine import Translator


def caption(source, direction="en", *, profile="military", decoded="model output"):
    engine = Engine.__new__(Engine)
    engine.profile = profile
    engine.model = "TinyASR-R" if direction == "en" else "small"
    engine.rules = caption_rules
    engine.map_name = engine.map_mode = None
    engine.radeon = False
    engine.transcribe = Mock(return_value=(source, 8))
    engine.decode_batch = Mock(side_effect=lambda items, *args: [decoded] * len(items))
    original, result = engine.caption(None, direction, "ko" if direction == "en" else "en")
    assert original == source
    engine.transcribe.assert_called_once()
    return engine, result


def call_examples():
    """Expanded examples shared by the snapshot comparison and the public pipeline."""
    for faction, state, punctuation in product(
            ["Enemy ", "Friendly ", ""], [" spotted", " down", ""], [".", "!", "?"]):
        yield "en", f"{faction}one tank{state}{punctuation}", punctuation != "?"
    for prefix, action, tail in product(
            ["Don't", "Do not"], ["push", "move", "shoot", "fire"], [".", "!", " until noon.", "?"]):
        yield "en", f"{prefix} {action}{tail}", tail in (".", "!")
    for address, side, obj, tail in product(
            ["", "3분대, "], ["적 ", "아군 "], ["전차", "보병", "HAB", "차량"],
            ["정확해요.", "정확합니까?", "정확하지 않습니다.", "정확한 것 같습니다."]):
        yield "ko", f"{address}{side}{obj} 마크 {tail}", tail == "정확해요."
    for call, place, speaker, tail in product(
            ["", "6분대, "], ["학교", "다리", "공장"], ["우리", "나"],
            ["태워줄 수 있어요?", "태워주지 마세요", "태워줄 수 없어요?"]):
        yield "ko", f"{call}{place} 앞에서 {speaker}도 {tail}", "없" not in tail


class SquadUpdateTests(unittest.TestCase):
    def test_direct_translation_boundaries(self):
        for lang, text, direct in call_examples():
            with self.subTest(text=text):
                item = caption_rules.prepare(text, lang, "ko" if lang == "en" else "en", squad=True)
                self.assertEqual(bool(item.direct_translation), direct)

    def test_short_calls_in_game_only(self):
        for source, expected in (
            ("Friendly one tank spotted.", "아군 전차 1대 발견."),
            ("Enemy one tank down!", "적 전차 1대 파괴!"),
            ("SL 7, copy?", "7분대, 수신 확인?"),
            ("Don’t shoot!", "사격 금지!"),
            ("Do not push.", "진입하지 마."),
        ):
            with self.subTest(source=source):
                engine, text = caption(source)
                self.assertEqual(text, expected)
                engine.decode_batch.assert_not_called()
                self.assertEqual(caption(source, profile="general")[1], "model output")

    def test_guesses_questions_and_conditions_need_context(self):
        for source in ("One tank down?", "Maybe one tank spotted.", "Do not push until dark.",
                       "Don't shoot unless I say so.", "One tank isn't down."):
            item = caption_rules.prepare(source, "en", "ko", squad=True)
            self.assertIsNone(item.direct_translation, source)

    def test_report_does_not_change_the_object_of_an_offer(self):
        tail = "it's either a HAB or a rally in that building, that's where they're coming out of."
        engine, text = caption("I can help, " + tail, decoded="도와줄게요")
        self.assertEqual(engine.decode_batch.call_args.args[0], ["I can help"])
        self.assertTrue(text.startswith("도와줄게요. "))
        self.assertIn("HAB나 랠리", text)
        self.assertNotIn("설치", text)
        self.assertFalse(engine.warnings)
        item = caption_rules.prepare("I can check, " + tail, "en", "ko", squad=True)
        self.assertIn("either", item.model_text)
        self.assertEqual(caption("I can help", decoded="도와줄게요")[1], "도와줄게요")

    def test_swapped_roles_preserve_model_text_with_warning(self):
        for source, decoded, warning in (
            ("Squad 2 hold. Squad 3 push.", "2분대 진격. 3분대 대기.", "분대"),
            ("500 ammo and 200 build.", "탄약 200, 건설 물자 500.", "탄약"),
            ("One enemy tank is north.", "적 전차 한 대가 남쪽에 있어요.", "방향"),
            ("Bearing 053.", "방위각 53.", "앞자리"),
            ("Don't shoot, move.", "사격하고 이동하지 마.", "금지"),
        ):
            output = caption_rules.finish(source, decoded, "en", "ko", squad=True)
            self.assertEqual(output.text, decoded)
            self.assertIn(warning, " ".join(output.warnings))
            self.assertFalse(caption_rules.finish(source, decoded, "en", "ko", squad=False).warnings)
        self.assertFalse(caption_rules.finish("Squad 2 hold. Squad 3 push.",
                                             "3분대 진격. 2분대 대기.", "en", "ko", squad=True).warnings)

    def test_addressed_korean_requests_and_reports(self):
        for source, expected in (
            ("6분대, 적 전차 마크 정확합니다", "Squad 6, Enemy tank mark is accurate."),
            ("2분대, 다리 앞에서 우리도 태워줄 수 있어요?", "Squad 2, can you pick us up in front of the bridge too?"),
            ("공장 쪽에서 적 햅 발견했어요", "Found enemy HAB at the factory."),
            ("2분대 보급차 마크 정확해요", "Squad 2, Logi mark is accurate."),
            ("5분대, 공항 입구에서 우리를 태워주지 마세요", "Squad 5, don't pick us up at the airport entrance."),
            ("우리 라디오 파지 마세요", "Don't dig down our radio."),
            ("라디오 파지 마세요", "Don't dig down the radio."),
            ("아군입니다. 사격 중지", "Friendly! Cease fire!"),
            ("아무도 안 보여요", "I can't see anyone."),
        ):
            engine, text = caption(source, "ko")
            self.assertEqual(text, expected)
            engine.decode_batch.assert_not_called()
            self.assertEqual(caption(source, "ko", profile="general")[1], "model output")

    def test_map_qualifiers_must_not_take_affirmative_shortcut(self):
        for source, required in (("아군 전차 마크 정확해요?", "friendly tank mark accurate?"),
                                 ("4분대, 적 HAB 마크 정확하지 않습니다", "isn't accurate"),
                                 ("적 전차 마크는 정확한 것 같습니다", "seems accurate")):
            engine, text = caption(source, "ko", decoded="The mark is accurate.")
            engine.decode_batch.assert_called_once()
            self.assertIn(required, text)
            self.assertFalse(engine.warnings)

    def test_wrong_cap_ordinal_is_not_silently_accepted(self):
        source = "네 번째 점령지에서 기다려."
        engine, text = caption(source, "ko", decoded="Wait at the 4th capture point.")
        self.assertEqual(text, "Wait at the fourth cap.")
        self.assertFalse(engine.warnings)
        engine, _ = caption(source, "ko", decoded="Wait at the 3rd capture point.")
        self.assertTrue(engine.warnings)

    def test_unconfirmed_sighting_does_not_become_a_report(self):
        engine, text = caption("공장 쪽에서 적 전차 발견하면 알려줘", "ko", decoded="Found an enemy tank at the factory.")
        engine.decode_batch.assert_called_once()
        self.assertIn("if you spot", text)
        engine, _ = caption("다리 쪽에서 아군 차량 발견하면 그대로 대기해", "ko", decoded="Wait at the bridge.")
        self.assertIn("발견 조건 누락 의심", engine.warnings)

    def test_basic_radio_still_requires_manual_playback(self):
        from radio.local_engine import Models
        models = Models.__new__(Models)
        models.full = False
        models.standard = Mock()
        source = "3분대, 로지 마크 정확해요"
        original, translated, warnings = models.translate(source)
        self.assertEqual(original, source)
        self.assertEqual(translated, "Squad 3, Logi mark is accurate.")
        self.assertIn("수동 재생", warnings[0])
        models.standard.return_value.decode_batch.assert_not_called()
        models.standard.return_value.decode_batch.return_value = ["It is accurate."]
        self.assertIn("isn't accurate", models.translate("적 전차 마크 정확하지 않습니다")[1])

    def test_optional_public_radio_retains_review(self):
        mt = Translator.__new__(Translator)
        mt.request = Mock(return_value={"choices": [{"message": {"content": "Wait at the 3rd capture point."},
                                                     "finish_reason": "stop"}]})
        self.assertEqual(mt.translate("사격 중지")[1], "Cease fire!")
        mt.request.assert_not_called()
        self.assertTrue(mt.translate("네 번째 점령지에서 기다려.")[2])
        mt.request.assert_called_once()
