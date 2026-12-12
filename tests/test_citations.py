import unittest

from api.citations import check_fact, pick_excerpt, resolve, strip_markers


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

    def test_the_papers_own_references_are_left_out(self):
        self.check("FEVER (ref. 56) is hard [2]. So is NQ (ref. 3, 7).", "FEVER is hard [1]. So is NQ.", ["c2"])

    def test_unknown_passages_are_dropped(self):
        self.check("A [9]. B [0] [2]. C [1-9999].", "A. B [1]. C [2][1][3][4].", ["c2", "c1", "c3", "c4"])

    def test_other_brackets_are_left_alone(self):
        self.check("A [CLS] token, [see here](http://x), x[i].", "A [CLS] token, [see here](http://x), x[i].", [])

    def test_wrong_number_is_corrected_when_another_passage_clearly_fits(self):
        passages = [passage(1, "Both strategies have limitations in a latency-sensitive scenario."),
                    passage(2, "LoRA also has limitations. It is not straightforward to batch inputs for different tasks.")]
        text, citations = resolve("According to passage [1], it is not straightforward to batch inputs for different tasks.", passages)
        self.assertTrue(text.startswith("According to the source [1], it is"))
        self.assertEqual([c["chunk_id"] for c in citations], ["c2"])
        # A loose paraphrase that no passage matches word for word keeps the model's choice.
        _, citations = resolve("Serving mixed workloads together remains awkward [1].", passages)
        self.assertEqual([c["chunk_id"] for c in citations], ["c1"])

    def test_missing_markers_are_added_only_for_plainly_supported_sentences(self):
        passages = [passage(1, "We evaluate on other collections."),
                    passage(2, "On MS MARCO, ColBERT reaches an MRR@10 of 34.9 while remaining efficient.")]
        text, citations = resolve("ColBERT reaches an MRR@10 of 34.9 on MS MARCO. It was widely adopted afterwards by many teams.", passages)
        self.assertEqual(text, "ColBERT reaches an MRR@10 of 34.9 on MS MARCO [1]. It was widely adopted afterwards by many teams.")
        self.assertEqual([c["chunk_id"] for c in citations], ["c2"])
        # One number that isn't in the passage is enough to leave it uncited.
        self.assertEqual(resolve("ColBERT reaches an MRR@10 of 39.9 on MS MARCO.", passages)[1], [])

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



class CheckFactTest(unittest.TestCase):
    PASSAGES = [passage(1, "We train on 9 million passages. Indexing takes 3 hours on four GPUs."),
                passage(2, "SBERT is com\u00adputationally ef\ufb01cient. On a GPU it is 9% faster than InferSent.")]

    def check(self, fact, quote, named):
        match = check_fact(fact, quote, named, self.PASSAGES)
        return match and (match[0], match[1][:20])

    def test_the_quote_is_looked_up_in_the_passages(self):
        quote = "On a GPU it is 9% faster than InferSent."
        self.assertEqual(self.check("SBERT is 9% faster than InferSent.", quote, 1), (1, "On a GPU it is 9% fa"))
        self.assertEqual(self.check("SBERT is 9% faster than InferSent.", quote, 0), (1, "On a GPU it is 9% fa"))  # wrong ID
        self.assertEqual(self.check("SBERT is 9% faster than InferSent.", quote, None), (1, "On a GPU it is 9% fa"))

    def test_references_inside_a_quote_do_not_matter(self):
        sentence = "LSTM [13] and gated recurrent [7] networks in particular are established in language modeling."
        self.assertTrue(check_fact(sentence, sentence.replace(" [13]", "").replace(" [7]", ""), 0, [passage(1, sentence)]))

    def test_unsupported_facts_get_no_citation(self):
        for fact, quote, named in (
            ("SBERT is 90% faster than InferSent.", "On a GPU it is 9% faster than InferSent.", 1),  # other number
            ("SBERT training costs 9% less than InferSent training.", "Training SBERT costs 9% less than training InferSent.", 1),  # made-up quote
            ("LoRA freezes pretrained weights.", "Indexing takes 3 hours on four GPUs.", 0),  # real quote, other topic
            ("LoRA freezes pretrained weights.", "", None),
        ):
            with self.subTest(fact, quote=quote):
                self.assertIsNone(self.check(fact, quote, named))

    def test_a_loose_paraphrase_is_replaced_by_the_sentence_from_the_paper(self):
        quote = "On a GPU it is 9% faster than InferSent."
        said = lambda fact: check_fact(fact, quote, 1, self.PASSAGES)[2]
        self.assertEqual(said("SBERT is 9% faster than InferSent."), "SBERT is 9% faster than InferSent.")
        self.assertEqual(said("It runs faster than InferSent, which lowers hosting costs."), f"\u201c{quote}\u201d")

    def test_a_missing_quote_is_fine_if_the_passage_states_the_fact(self):
        self.assertEqual(self.check("Indexing takes 3 hours on four GPUs.", "", 0), (0, "Indexing takes 3 hou"))


if __name__ == "__main__":
    unittest.main()
