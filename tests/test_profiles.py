import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import caption_rules
from engine import Engine, LANGUAGES


class ProfileTests(unittest.TestCase):
    def test_confirm_radio_check_only_with_matching_addresses(self):
        source = "Squad 3 three copies Squad 3."
        for second, confirmed in [(("Squad 3 do you copy Squad 3.", 9), True),
                                  (("Squad 5 do you copy Squad 5.", 9), False),
                                  (("Squad 3 do you copy Squad 3.", 128), False),
                                  (RuntimeError("decode"), False)]:
            with self.subTest(second=second):
                engine = self.engine("military", source, "원래 결과")
                engine.model, engine.radeon = "small", False
                engine.transcribe = Mock(side_effect=[(source, 9), second])
                original, result = engine.caption([0]*48000, "en", "ko")
                self.assertEqual(original, source)
                self.assertEqual(result, "3분대, 수신 확인되나요? 3분대?" if confirmed else "원래 결과")
                self.assertEqual([c.kwargs["beam"] for c in engine.transcribe.call_args_list], [1, 3])

    def test_rrb_recheck_is_map_scoped(self):
        for name, count in [("Manicouagan", 2), ("Narva", 1), (None, 1)]:
            engine = self.engine("military", "Push for RB.", "이동")
            engine.map_name, engine.map_mode = name, "RAAS"
            engine.radeon = False
            engine.transcribe = Mock(side_effect=[("Push for RB.", 5), ("Push for RRB.", 6)])
            original, _ = engine.caption([0]*48000, "en", "ko")
            self.assertEqual(original, "Push for RB.")
            self.assertEqual(engine.transcribe.call_count, count)
            if count == 2:
                self.assertEqual(engine.transcribe.call_args.kwargs["beam"], 5)
                engine.tokenizer.encode.assert_called_once_with("Push for RRB.", out_type=str)

    def test_skip_redundant_or_unsupported_radio_recheck(self):
        for profile, radeon, model in [("military", True, "small"), ("military", False, "tiny"),
                                       ("general", False, "small")]:
            engine = self.engine(profile, "", "일반 결과")
            engine.radeon, engine.model = radeon, model
            engine.transcribe = Mock(return_value=("Squad 3 three copies Squad 3.", 9))
            engine.caption([0]*48000, "en", "ko")
            self.assertEqual(engine.transcribe.call_count, 1)

    def test_prompt_consumes_retry_budget(self):
        engine = self.engine("military", "cut the objective")
        engine.rules = Mock()
        engine.rules.prepare.return_value = None
        engine.caption([0]*48000, "en", "ko")
        self.assertEqual(engine.asr.recognize.call_count, 2)
        self.assertIsNone(engine.rules.prepare.call_args.kwargs["verify_first_half"])

    def engine(self, profile, spoken, raw="", target="ko"):
        engine = Engine.__new__(Engine)
        engine.profile = profile
        engine.model = "tiny"
        engine.rules = caption_rules
        engine.map_name = engine.map_mode = None
        engine.radeon = True
        engine.asr = Mock()
        engine.asr.recognize.return_value = spoken
        engine.tokenizer = Mock()
        engine.tokenizer.encode.return_value = ["source"]
        engine.tokenizer.decode.return_value = raw
        engine.mt = Mock()
        engine.mt.translate_batch.return_value = [
            SimpleNamespace(hypotheses=[[LANGUAGES[target][1], "translated", "</s>"]])]
        return engine

    def test_general_and_other_language_keep_original_pipeline(self):
        for profile, target in [("general", "ko"), ("military", "ja")]:
            engine = self.engine(profile, "Copy that.", "model output", target)
            self.assertEqual(engine.caption(None, "en", target), ("Copy that.", "model output"))
            engine.tokenizer.encode.assert_called_once_with("Copy that.", out_type=str)

    def test_game_shortcut_and_noise_do_not_run_translation(self):
        for speech, result in [("Copy that.", ("Copy that.", "확인.")), ("[music]", None)]:
            engine = self.engine("military", speech)
            self.assertEqual(engine.caption(None, "en", "ko"), result)
            engine.mt.translate_batch.assert_not_called()

    def test_normalized_model_input_keeps_original_transcript(self):
        engine = self.engine("military", "B T R.", "BTR.")
        self.assertEqual(engine.caption(None, "en", "ko"), ("B T R.", "BTR."))
        engine.tokenizer.encode.assert_called_once_with("BTR.", out_type=str)

    def test_vehicle_question_splits_article_only_in_military_translation_input(self):
        question = "Is that an APC or ABTR?"
        e = self.engine("military", question, "APC 아니면 BTR인가요?")
        self.assertEqual(e.caption(None, "en", "ko")[0], question)
        e.tokenizer.encode.assert_called_once_with("Is that an APC or a BTR?", out_type=str)
        for profile, text in (("general", question), ("military", question[:-1]+"-82?"),
                              ("military", "The file is ABTR."), ("military", "Is this a car or ABTR?")):
            e = self.engine(profile, text, "예시")
            e.caption(None, "en", "ko")
            e.tokenizer.encode.assert_called_once_with(text, out_type=str)

    def test_scoped_map_and_warning_metadata(self):
        engine = self.engine("military", "We selected airport terminal.", "ZXQAZ를 선택했어요.")
        engine.map_name, engine.map_mode = "Al Basrah", "AAS"
        self.assertEqual(engine.caption(None, "en", "ko")[1], "Airport Terminal을 선택했어요.")
        engine.tokenizer.decode.return_value = "ZXQA"
        original, translated = engine.caption(None, "en", "ko")
        self.assertIn(original, translated)
        self.assertNotIn("ZXQ", translated)
        self.assertIn("용어 복원 실패", engine.warnings)
        engine.asr.recognize.return_value = "Copy that."
        engine.caption(None, "en", "ko")
        self.assertEqual(engine.warnings, ())

    def test_map_label_keeps_second_sentence(self):
        engine = self.engine("military", "We selected airport terminal. It was all or nothing.", "ZXQAZ를 선택했어요.")
        engine.map_name, engine.map_mode = "Al Basrah", "AAS"
        self.assertEqual(engine.caption(None, "en", "ko")[1], "Airport Terminal을 선택했어요. 모 아니면 도였어요.")

    def test_negation_warning_preserves_model_text(self):
        engine = self.engine("military", "Don't worry.", "걱정해요.")
        self.assertEqual(engine.caption(None, "en", "ko")[1], "걱정해요.")
        self.assertIn("부정/금지 표현 누락 의심", engine.warnings)

    def test_verified_prefix_rechecks_half_once(self):
        import numpy as np
        samples = np.zeros(64000, dtype=np.float32)
        prefix = "I like this new lobby."
        engine = self.engine("military", "", "이 로비가 좋아요.")
        engine.asr.recognize.side_effect = [prefix + " " + "hmm " * 15, (prefix, 8)]
        self.assertEqual(engine.caption(samples, "en", "ko"), (prefix, "이 로비가 좋아요."))
        self.assertTrue(engine.partial)
        self.assertEqual(len(engine.asr.recognize.call_args.args[0]), 32000)
        self.assertTrue(engine.asr.recognize.call_args.kwargs["with_tokens"])

    def test_corrections_apply_only_to_successful_decodes(self):
        engine = self.engine("military", "My squad is here.", "내 팀이 여기 있어요.")
        self.assertEqual(engine.caption(None, "en", "ko")[1], "내 분대가 여기 있어요.")
        engine.mt.translate_batch.return_value = [SimpleNamespace(hypotheses=[["bad"]])]
        self.assertEqual(engine.caption(None, "en", "ko")[1], "번역이 완결되지 않았습니다.")
