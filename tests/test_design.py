"""V11: designed voices — the store, the words the model is told, which card speaks, and the live level (no model)."""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "Sources"))
try:
    import numpy as np
    import worker as W
    import cns_vox as V
    V.W = W
except ImportError:
    np = V = None


def card(folder, stamp, description="a man"):
    open(os.path.join(folder, "d%d.wav" % stamp), "wb").close()
    with open(os.path.join(folder, "d%d.json" % stamp), "w") as f:
        json.dump({"description": description, "language": "en", "text": "Hi"}, f)


@unittest.skipUnless(V, "numpy not available")
class Designed(unittest.TestCase):
    def test_only_whole_cards_and_nine_of_them_with_the_chosen_one_kept(self):
        with tempfile.TemporaryDirectory() as d:
            for i in range(1, 12):
                card(d, i)
            open(os.path.join(d, "d99.wav"), "wb").close()  # a stopped job: sound without words
            self.assertEqual(len(V.cards(d)), 11)
            V._prune(d, {"d1"})
            self.assertEqual([c["id"] for c in V.cards(d)], ["d1"] + ["d%d" % i for i in range(4, 12)])

    def test_speak_keeps_one_person(self):
        with tempfile.TemporaryDirectory() as d:
            card(d, 1, "a man")
            card(d, 2, "a woman")
            card(d, 3, "a man")
            ask = lambda **design: V.card_for({"design": dict(dir=d, **design)}, "en")["id"]
            self.assertEqual(ask(id="d2", description="a man"), "d2")    # the chosen one, whatever the words say now
            self.assertEqual(ask(id="", description="a  man"), "d3")     # none chosen: the newest of these words
            with self.assertRaises(ValueError):
                ask(id="d9", description="a man", strict=True)          # the API names a card that is gone

    def test_what_the_model_is_told(self):
        said = V.describe("a tired detective", "ru", "man")
        self.assertIn("native Russian man", said)
        self.assertIn("clear smooth voice", said)
        self.assertNotIn("clear smooth", V.describe("an old hoarse voice", "en"))
        self.assertNotIn(" man,", V.describe("a young woman", "en", "man"))
        self.assertEqual(V.describe("", "en"), "")

    def test_live_pieces_come_out_at_the_level_of_the_file(self):
        sr = 48000
        t = np.arange(sr * 4) / sr
        quiet = (0.02 * np.sin(2 * np.pi * 220 * t)).astype(np.float32)
        level = V._Level()
        out = np.concatenate([level(quiet[a: a + 30720], sr) for a in range(0, len(quiet), 30720)])
        self.assertAlmostEqual(W.cns_loudness.integrated(out, sr), -20.5, delta=1.0)


if __name__ == "__main__":
    unittest.main()
