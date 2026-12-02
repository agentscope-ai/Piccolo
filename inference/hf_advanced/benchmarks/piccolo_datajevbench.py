"""Run DataJevBench with its official Python engine factory and scorer."""

from piccolo_benchmark import LocalCandidates


def create_engine(model, precision):
    engine = LocalCandidates(model, precision)

    def predict(request):
        probabilities, _ = engine.predict(request["state"], {"decision": request["question"]})
        distribution = probabilities["decision"]
        answer = min(distribution, key=lambda label: (-distribution[label], label))
        return {"answer": answer, "probabilities": distribution}

    return predict
