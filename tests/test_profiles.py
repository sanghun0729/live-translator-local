import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import caption_rules
from engine import Engine, LANGUAGES


class ProfileTests(unittest.TestCase):
    def engine(self, profile, spoken, raw="", target="ko"):
        engine = Engine.__new__(Engine)
        engine.profile = profile
        engine.rules = caption_rules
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

    def test_corrections_apply_only_to_successful_decodes(self):
        engine = self.engine("military", "My squad is here.", "내 팀이 여기 있어요.")
        self.assertEqual(engine.caption(None, "en", "ko")[1], "내 분대가 여기 있어요.")
        engine.mt.translate_batch.return_value = [SimpleNamespace(hypotheses=[["bad"]])]
        self.assertEqual(engine.caption(None, "en", "ko")[1], "번역이 완결되지 않았습니다.")
