import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import game_phrases as gp
from engine import Engine


class PhraseTests(unittest.TestCase):
    def test_capture_object_and_literal_uses(self):
        self.assertEqual(gp.model_english("The blue team is capping their objective."),
                         "The blue team is capturing their control point.")
        for text in ("They capped the budget.", "They capped the objective at ten.",
                     "They capped the objective lens.", "Go for a swim."):
            self.assertEqual(gp.model_english(text), text)

    def test_holding_a_wall_depends_on_the_subject_and_game_context(self):
        source = "The team kept holding that wall near the objective."
        self.assertIn("kept defending that wall", gp.model_english(source))
        literal = "The team kept holding that wall for the photo."
        self.assertEqual(gp.model_english(literal), literal)

    def test_cut_needs_matching_audio_context(self):
        original = "In 2 minutes they cut the flag."
        self.assertEqual(gp.confirmed_capture(original, "In two minutes they captured the flag."),
                         "In 2 minutes they captured the flag.")
        for other in ("They did not capture the flag.", "In two minutes they captured the objective.",
                      "In two minutes they cut the flag.", ""):
            self.assertEqual(gp.confirmed_capture(original, other), original)
        self.assertEqual(gp.confirmed_capture("So we saw the team cut the flag.",
                                              "We saw the team cap the flag."),
                         "So we saw the team cap the flag.")
        for literal in ("We cut the flag into strips.", "Cut this objective from the tutorial."):
            self.assertIsNone(gp.HEARD_CUT.search(literal))

    def test_idiom_requires_a_complete_clause(self):
        self.assertEqual(gp.direct_idiom("It was all-or-nothing.", ""), "모 아니면 도였어요.")
        self.assertEqual(gp.parts("There is no plan B. It's all or nothing."),
                         ["There is no plan B.", "It's all or nothing."])
        self.assertIsNone(gp.direct_idiom("This is not all or nothing.", ""))
        self.assertIsNone(gp.direct_idiom("It is all nothing.", ""))
        self.assertEqual(gp.direct_idiom("It is all nothing.", "There is no alternative."), "모 아니면 도예요.")
        self.assertEqual(gp.parts("Mr. Lee is in the U.S. lobby."), ["Mr. Lee is in the U.S. lobby."])

    def test_terms_and_missing_purpose(self):
        self.assertEqual(gp.korean_terms("We have no plan B.", "B 계획은 없어요."), "플랜 B는 없어요.")
        source = "They must reach the objective to stop them capping."
        self.assertTrue(gp.missing_capture_purpose(source, "그들을 막아야 해요."))
        self.assertFalse(gp.missing_capture_purpose(source, "거점 점령을 막아야 해요."))

    def test_multisentence_batch_fallback_keeps_readable_neighbors(self):
        e = Engine.__new__(Engine)
        e.profile, e.model, e.map_name, e.map_mode = "military", "tiny", None, None
        import caption_rules
        e.rules = caption_rules
        e.radeon = False
        e.transcribe = Mock(return_value=("See you. Take care. It was all or nothing.", 0))
        e.tokenizer = Mock()
        e.tokenizer.encode.return_value = ["input"]
        e.tokenizer.decode.side_effect = ["또 봐요", "⁇"]
        e.mt = Mock()
        sample = SimpleNamespace(hypotheses=[["kor_Hang", "output", "</s>"]])
        e.mt.translate_batch.return_value = [sample, sample]
        original, text = e.caption(None, "en", "ko")
        self.assertEqual(original, e.transcribe.return_value[0])
        self.assertEqual(text, "또 봐요. [원문] Take care. 모 아니면 도였어요.")
        self.assertTrue(e.warnings)
        self.assertEqual(len(e.mt.translate_batch.call_args.args[0]), 2)
        e.mt.translate_batch.assert_called_once()
