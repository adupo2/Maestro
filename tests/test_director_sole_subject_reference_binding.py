"""Unnamed references bind to the only character in a shot, never otherwise."""

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from services.director.h3_dialogue import _reference_relationships

REFERENCES = [
    {"type": "image", "filename": "portrait.png", "role": ""},
    {"type": "audio", "filename": "voice.flac", "audio_intent": "voice", "role": ""},
]
WOMAN = {
    "character_id": "char_0",
    "speaker_name": "Tall Woman",
    "visual_description": "Tall Woman, red hair, yellow shirt.",
}
REGISTRY = {"char_0": {"stable_id": "(S1)", "speaker_name": "Tall Woman"}}


class SoleSubjectReferenceBindingTests(unittest.TestCase):
    def test_unnamed_picture_and_voice_bind_to_the_only_subject(self):
        definitions, _, _, sources, details, _ = _reference_relationships(
            REFERENCES, [WOMAN], REGISTRY, "",
        )
        self.assertEqual(
            definitions,
            ["<Audio 1> is the voice-timbre reference for <Subject 1> (S1)."],
        )
        self.assertEqual(list(sources), [1])
        self.assertTrue(any("<Subject 1> uses facial" in item for item in details))
        self.assertFalse(any("supplied audio reference" in item for item in definitions))

    def test_two_subjects_or_two_unnamed_voices_stay_unbound(self):
        man = {"character_id": "char_1", "speaker_name": "Bob", "visual_description": "a man"}
        definitions, *_ = _reference_relationships(REFERENCES, [WOMAN, man], {}, "")
        self.assertIn(
            "<Audio 1> is the voice-timbre reference for the supplied audio reference.",
            definitions,
        )

        two_voices = REFERENCES + [
            {"type": "audio", "filename": "other.flac", "audio_intent": "voice", "role": ""},
        ]
        definitions, *_ = _reference_relationships(two_voices, [WOMAN], REGISTRY, "")
        self.assertFalse(any("<Subject 1>" in item for item in definitions), definitions)


if __name__ == "__main__":
    unittest.main()
