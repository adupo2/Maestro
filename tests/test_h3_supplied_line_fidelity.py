"""Supplied quoted lines must stay exact, attributed, and in story order."""

from pathlib import Path
import sys
import unittest


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from services.adaptive_enhancement import adaptive_dialogue_expansion_requested
from services.h3_story_ledger import (
    _canonicalize_h3_dialogue_speakers,
    _expected_dialogue_events,
    _explicit_speech_action_order,
    extract_locked_dialogue,
)


PROMPT = (
    'Maghla says joyfully in french "Salut les gars ! Aujourd\'hui on va faire la '
    "dégustation de ces nouveaux bonbons au goût mystère, on va voir ce que ça "
    "donne ! Allez c'est parti\". while talking, she shows to the camera a small "
    "blue candy. once she's finished talking, she eats the candy and chews it. "
    "camera remains static the whole time.\n\n"
    "Maghla keeps chewing. as she chews, the tip of her nose slowly turns blue, "
    "then the blue color slowly spreads over her whole skin on her whole body. "
    "only her skin turns blue, her clothes remain the same. after she realizes, "
    "she observes her own body and says in french \"qu'est ce que... oh c'est "
    "quoi ce bordel là ? qu'est ce qu'il m'arrive ?\". the camera remains static "
    "the whole time."
)


class SuppliedLineFidelityTests(unittest.TestCase):
    def test_timing_references_to_talking_do_not_request_invented_lines(self):
        self.assertFalse(adaptive_dialogue_expansion_requested(PROMPT))
        self.assertTrue(adaptive_dialogue_expansion_requested(
            'Nora says "Hi". Then she talks about her day with the camera.'
        ))

    def test_spoken_language_comes_from_the_quote_cue(self):
        lines = extract_locked_dialogue(PROMPT)
        self.assertEqual([line["language"] for line in lines], ["French", "French"])
        self.assertEqual(lines[0]["delivery"], "joyfully")
        self.assertEqual(
            extract_locked_dialogue('Tom says "Hello there".')[0]["language"],
            "English",
        )

    def test_pronoun_led_line_belongs_to_the_sole_cast_member(self):
        lines = _canonicalize_h3_dialogue_speakers(
            extract_locked_dialogue(PROMPT), ["Maghla"],
        )
        self.assertEqual([line["speaker"] for line in lines], ["Maghla", "Maghla"])
        self.assertEqual(
            _expected_dialogue_events(PROMPT, lines),
            {"D1": "E1", "D2": "E9"},
        )

    def test_following_sentences_time_actions_against_the_line(self):
        self.assertEqual(
            _explicit_speech_action_order(PROMPT),
            {"D1": {
                "during_speech": "she shows to the camera a small blue candy",
                "after_speech": "she eats the candy and chews it",
            }},
        )


if __name__ == "__main__":
    unittest.main()
