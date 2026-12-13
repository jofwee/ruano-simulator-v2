"""The AI training can be stopped and started again (plan.md section 8: the heavy jobs run on a borrowed computer)."""
import tempfile
import unittest
from pathlib import Path

import torch

from ruano import dqn


def train(out, **more):
    return dqn.train(episodes=8, count=300, seed=3, out=out, log=lambda line: None, save_every=2, **more)


class ResumeTests(unittest.TestCase):
    def test_a_stopped_and_resumed_training_ends_exactly_like_an_uninterrupted_one(self):
        with tempfile.TemporaryDirectory() as folder:
            straight, broken = Path(folder) / "straight" / "ai", Path(folder) / "broken" / "ai"
            net, info = train(straight)
            self.assertIsNotNone(info["history_tail"][-1]["loss"])          # it really did learn something
            self.assertEqual(train(broken, stop_at=5), (None, None))
            self.assertTrue((broken / dqn.STATE_FILE).is_file())
            self.assertFalse((broken / "checkpoint.json").exists())         # a half-trained AI is never frozen
            lines = []
            resumed, again = dqn.train(episodes=8, count=300, seed=3, out=broken, log=lines.append, save_every=2)
            self.assertTrue(any("continuing from episode 5" in line for line in lines), lines)
            for name, value in net.state_dict().items():
                self.assertTrue(torch.equal(value, resumed.state_dict()[name]), name)
            self.assertEqual(info["history_tail"], again["history_tail"])
            self.assertFalse((broken / dqn.STATE_FILE).exists())

    def test_a_saved_training_is_not_continued_with_different_settings(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder) / "ai"
            train(out, stop_at=2)
            with self.assertRaises(ValueError):
                dqn.train(episodes=8, count=301, seed=3, out=out, log=lambda line: None)


if __name__ == "__main__":
    unittest.main()
