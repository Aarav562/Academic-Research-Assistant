import unittest

from api.citations import pick_excerpt, resolve, strip_markers


def passage(n, content="Text."):
    return {"content": content, "metadata": {"paper_id": f"p{n}", "chunk_id": f"c{n}", "page": n, "section": ""}}


PASSAGES = [passage(n) for n in range(1, 5)]


class ResolveTest(unittest.TestCase):
    def check(self, answer, expected, chunks):
        text, citations = resolve(answer, PASSAGES)
        self.assertEqual(text, expected)
        self.assertEqual([c["chunk_id"] for c in citations], chunks)
        self.assertEqual([c["marker"] for c in citations], list(range(1, len(chunks) + 1)))

    def test_renumbers_in_reading_order(self):
        self.check("A [3]. B [1]. C [3].", "A [1]. B [2]. C [1].", ["c3", "c1"])

    def test_marker_styles(self):
        self.check("A [2, 4].", "A [1][2].", ["c2", "c4"])
        self.check("A [2-4].", "A [1][2][3].", ["c2", "c3", "c4"])
        self.check("A [Passage 2].", "A [1].", ["c2"])
        self.check("A [2][2].", "A [1][1].", ["c2"])

    def test_unknown_passages_are_dropped(self):
        self.check("A [9]. B [0] [2]. C [1-9999].", "A. B [1]. C [2][1][3][4].", ["c2", "c1", "c3", "c4"])

    def test_other_brackets_are_left_alone(self):
        self.check("A [CLS] token, [see here](http://x), x[i].", "A [CLS] token, [see here](http://x), x[i].", [])

    def test_strip_markers(self):
        self.assertEqual(strip_markers("A is B [1][2]. C [3]."), "A is B. C.")


class ExcerptTest(unittest.TestCase):
    def test_marker_after_the_full_stop_belongs_to_that_sentence(self):
        chunk = passage(1, "Costs are high. Weights stay frozen during training.")
        _, citations = resolve("LoRA keeps weights frozen during training. [1] It is cheap.", [chunk])
        self.assertTrue(citations[0]["excerpt"].startswith("Weights stay frozen"))

    def test_picks_the_sentence_the_claim_is_about(self):
        content = ("Paper: LoRA | Section: Intro\nLarge models are costly. LoRA freezes the pretrained weights. "
                   "It adds low-rank matrices.")
        excerpt = pick_excerpt(content, "LoRA keeps pretrained weights frozen")
        self.assertTrue(excerpt.startswith("LoRA freezes the pretrained weights."))
        self.assertIn(excerpt, content)

    def test_long_sentences_are_cut_at_a_word(self):
        excerpt = pick_excerpt("word " * 200, "word")
        self.assertTrue(len(excerpt) <= 320 and excerpt.endswith("word"))


if __name__ == "__main__":
    unittest.main()
