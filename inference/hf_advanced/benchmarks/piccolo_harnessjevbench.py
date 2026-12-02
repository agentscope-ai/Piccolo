"""Run HarnessJevBench Hard and Soft with the official Python engine interface."""

from piccolo_benchmark import LocalCandidates


class PiccoloHarness:
    def __init__(self, model, precision, checkpoint_revision):
        self.engine = LocalCandidates(model, precision)
        self.model = model
        self.provenance = {"checkpoint_revision": checkpoint_revision, "backend": "piccolo-hf"}

    def runtime(self):
        return self.engine.runtime

    def __call__(self, state, questions):
        distributions, prompt_tokens = self.engine.predict(state, questions)
        answers = {}
        for question_id, question in questions.items():
            probabilities = distributions[question_id]
            kind = question["type"]
            if kind == "noul":
                answers[question_id] = {"type": kind, "noul": probabilities["true"]}
            elif kind == "choice":
                choice = max(question["criteria"], key=probabilities.__getitem__)
                answers[question_id] = {"type": kind, "choice": choice, "probabilities": probabilities}
            else:
                score = sum(int(key) * probability for key, probability in probabilities.items())
                answers[question_id] = {"type": kind, "score": score, "probabilities": probabilities}
        return {"model": self.model, "answers": answers}, {"prompt_tokens": prompt_tokens}
