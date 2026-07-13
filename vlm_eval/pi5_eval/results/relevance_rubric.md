# Answer relevance grading rubric (manual, 1-5 Likert)

Applied to results/transcript_pi5.json in order, one integer score per
non-error item, saved as a JSON array to results/relevance_scores.json,
e.g. [5, 4, 5, 3, ...]. This is the one Table 4.2 metric defined as a human
Likert rating, so it is not computed automatically.

- 5 - precise, directly on-topic, answers exactly what was asked, no
      unnecessary padding.
- 4 - correct/relevant but with extra unrequested elaboration (still
      on-topic).
- 3 - relevant but generic, rambling, or drifts into speculation not
      grounded in the image.
- 2 - weakly relevant / mostly padding.
- 1 - does not address the question.

Relevance is about whether the answer addresses what was asked, independent
of whether it is factually correct (that's answer_accuracy).
