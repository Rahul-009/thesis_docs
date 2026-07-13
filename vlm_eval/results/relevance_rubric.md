# Answer relevance grading rubric (manual, 1-5 Likert)

Applied to `transcript.json` in order, one score per item, saved to `relevance_scores.json`.
This is the one metric the thesis defines as a human Likert rating (S4.3), so it cannot be
computed automatically; scores below were assigned by reading each (question, image, model
answer) triple against this rubric — relevance is about whether the answer addresses what was
asked, independent of whether it is factually correct (that's `answer_accuracy`).

- **5** - precise, directly on-topic, answers exactly what was asked with no unnecessary padding.
- **4** - correct/relevant but with extra unrequested elaboration (still on-topic).
- **3** - relevant but generic, rambling, or drifts into speculation not grounded in the image.
- **2** - weakly relevant / mostly padding.
- **1** - does not address the question.

Item 21 (hallway, "What type of space is shown?") scored 3: the model added speculative claims
("could indicate that it is part of an office building", "can also serve as a reference point for
visitors to navigate") not verifiable from the image, beyond directly answering the question.
