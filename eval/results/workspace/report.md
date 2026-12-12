# Workspace evaluation

What the app shows people, checked item by item on the 8 sample papers. The notes, the expected links and the topics are the `held_out` part of `eval/workspace_set.json`, written before the first run.

**Who judged:** Claude, the AI model that also wrote the app, and nobody else. The approaches were shuffled and judged before looking up whether they came from notes or from papers alone. With so few items, a difference of a few points means nothing.

**What changed along the way:** The first run with `qwen3:8b` showed that the server rejected facts with genuine quotes when the model worded them freely. That was fixed, and its approaches were collected again. The approaches from `llama3.2` are from before the fix.

## Citations in chat answers

- Cited claims whose passage supports them: **17 of 19 (89%)**, from 12 questions
- Questions without an answer in the papers that got no cited answer: 2 of 2 (100%)

## Suggested links

Meaningful means that the type, the direction and the reason are right.

| Model | Suggested links that are meaningful | Expected links found | Pairs compared | Seconds |
|---|---|---|---|---|
| llama3.2 | **1 of 8 (12%)** | 0 of 8 (0%) | 14 of 136 | 91 |
| qwen3:8b | **5 of 6 (83%)** | 4 of 8 (50%) | 14 of 136 | 221 |

## Research approaches: notes and links, or paper search alone

### llama3.2

| | Notes and links | Papers alone |
|---|---|---|
| Approaches | 14 | 17 |
| Facts with a cited passage | 31 of 38 (82%) | 40 of 51 (78%) |
| Cited facts the passage supports | 29 of 31 (94%) | 39 of 40 (98%) |
| Papers cited per approach | 1.1 | 1.3 |
| Fits the chosen notes | 13 of 14 (93%) | 16 of 17 (94%) |
| Question not already answered in these papers | 5 of 14 (36%) | 5 of 17 (29%) |
| Test could prove it wrong | 9 of 14 (64%) | 10 of 17 (59%) |
| All three | **3 of 14 (21%)** | **4 of 17 (24%)** |
| Seconds per request | 55 | 59 |

### qwen3:8b

| | Notes and links | Papers alone |
|---|---|---|
| Approaches | 18 | 18 |
| Facts with a cited passage | 53 of 54 (98%) | 54 of 54 (100%) |
| Cited facts the passage supports | 53 of 53 (100%) | 53 of 54 (98%) |
| Papers cited per approach | 1.3 | 1.3 |
| Fits the chosen notes | 18 of 18 (100%) | 18 of 18 (100%) |
| Question not already answered in these papers | 13 of 18 (72%) | 13 of 18 (72%) |
| Test could prove it wrong | 16 of 18 (89%) | 17 of 18 (94%) |
| All three | **12 of 18 (67%)** | **12 of 18 (67%)** |
| Seconds per request | 286 | 292 |

## What went wrong

- `c17` none of its three passages says what the DPR paper focuses on, and one is from the Transformer paper
- `c19` ReAct is a way of prompting; the passages don't say that reasoning and acting are used to fine-tune the model
- `llama3.2/l2` the prefix tuning note says nothing about updating knowledge
- `llama3.2/l3` a note about the cost of fine-tuning doesn't address invented facts
- `llama3.2/l4` no such limitation is addressed, and the reason doesn't follow from the notes
- `llama3.2/l5` the pretraining note makes no claim about sentence embeddings
- `llama3.2/l6` right pair, wrong type: dense retrieval solves the problem, it doesn't contradict it
- `llama3.2/l7` invented: fine-tuning doesn't make recurrent networks parallel
- `llama3.2/l8` the notes don't disagree about anything
- `qwen3:8b/l2` two separate limitations; neither supports the other
- `llama3.2/a9.1` the passage says earlier work didn't use models this way, not that they can't
- `llama3.2/a9.2` supported, but copied without saying what "this" refers to
- `llama3.2/a10.2` the passage explains the drop with retrieval in general, not with dense retrieval
- `llama3.2/a13` proposes to combine the two, but the test only compares them
- `llama3.2/a14.2` the passage speaks of ReAct only, not of RAG
- `llama3.2/a15` asks about efficiency but measures only translation quality (BLEU)
- `llama3.2/a20` gets the verdict backwards: attention doing worse would speak for the idea, not against it
- `llama3.2/a22` comparing a Transformer with a recurrent network doesn't test improving the recurrent one
- `llama3.2/a23` already states its result instead of naming one that would prove it wrong
- `llama3.2/a25` compares multi-head attention with self-attention, though the one is a form of the other
- `llama3.2/a28` compares BERT with BERT: it already uses self-attention
- `llama3.2/a30` the cited passage already answers it
- `llama3.2/a31` already states its result instead of naming one that would prove it wrong
- `qwen3:8b/a1` the Sentence-BERT paper already tests RoBERTa
- `qwen3:8b/a3` the LoRA paper already combines LoRA with prefix tuning, on MNLI too
- `qwen3:8b/a4` a trade-off is the hypothesis, but the named result would speak against one
- `qwen3:8b/a5.1` the axis label of a figure, not a fact
- `qwen3:8b/a6` this is what the ReAct paper does
- `qwen3:8b/a7.3` a formula that says little without its context
- `qwen3:8b/a10` DPR already uses BERT, so the test compares it with itself
- `qwen3:8b/a18` its own cited fact already gives the limits
- `qwen3:8b/a19` the BERT paper already shows this on SQuAD
- `qwen3:8b/a22` measures the harm done by biased sources, not a way to resist it
- `qwen3:8b/a23` this is Sentence-BERT
- `qwen3:8b/a26` blames ReAct for a weakness that the passage describes in earlier work
- `qwen3:8b/a30` its own cited fact already answers it
- `qwen3:8b/a34` the RAG paper already reports BART without retrieval on FEVER
- `qwen3:8b/a36` the Transformer paper already varies the number of heads
