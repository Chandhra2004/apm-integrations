import argparse
import json

from pathlib import Path
from datetime import datetime, timezone

from app.evaluation.dataset import (
    DATASET_VERSION,
    get_evaluation_cases,
)

from app.evaluation.evaluator import (
    evaluate_report,
    summarize_results,
)

from app.services.research_service import run_research

from app.guides.repository import atomic_write_json


PROJECT_DIR = Path(__file__).resolve().parents[3]

EVALUATION_DIR = (
    PROJECT_DIR / "data" / "evaluations"
)


def run_evaluation(
    provider: str | None = None,
    limit: int | None = None,
) -> dict:

    cases = get_evaluation_cases(provider)

    if limit is not None:
        if limit < 1:
            raise ValueError("Limit must be positive.")

        cases = cases[:limit]

    results = []

    for case in cases:

        print(
            f"Evaluating {case['id']}..."
        )

        try:

            report = run_research(
                provider=case["provider"],
                question=case["question"],
            )

            result = evaluate_report(
                case,
                report,
            )

            result["report"] = report

        except Exception as exc:

            result = {
                "id": case["id"],
                "provider": case["provider"],
                "passed": False,
                "execution_error": True,
                "error_type": type(exc).__name__,
            }

        results.append(result)

    output = {
        "dataset_version": DATASET_VERSION,
        "generated_at": datetime.now(
            timezone.utc
        ).isoformat(),
        "summary": summarize_results(results),
        "results": results,
    }

    EVALUATION_DIR.mkdir(
        parents=True,
        exist_ok=True,
    )

    timestamp = datetime.now(
        timezone.utc
    ).strftime("%Y%m%d-%H%M%S-%f")

    path = (
        EVALUATION_DIR
        / f"evaluation-{timestamp}.json"
    )

    atomic_write_json(path, output)

    return output


if __name__ == "__main__":

    parser = argparse.ArgumentParser()

    parser.add_argument("--provider")
    parser.add_argument("--limit", type=int)

    args = parser.parse_args()

    output = run_evaluation(
        provider=args.provider,
        limit=args.limit,
    )

    print(json.dumps(
        output["summary"],
        indent=2,
    ))