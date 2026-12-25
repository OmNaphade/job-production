import json
from datetime import UTC, datetime
from pathlib import Path

from jobalert.matching import SearchProfile, match_jobs
from jobalert.models import Job

NOW = datetime(2026, 12, 25, tzinfo=UTC)
FIXTURE = Path(__file__).parent / "fixtures" / "matching_eval.json"


def test_labeled_matching_dataset_precision_at_ten():
    dataset = json.loads(FIXTURE.read_text(encoding="utf-8"))
    profile = SearchProfile(**dataset["profile"])
    jobs = [
        Job(
            title=entry["title"],
            company="Evaluation Company",
            location=entry["location"],
            link=f"https://evaluation.example/{entry['id']}",
            source="evaluation",
            extra=entry.get("description", ""),
            skills=entry.get("skills", []),
            salary_lpa=entry.get("salary"),
            salary_currency=entry.get("salary_currency"),
            posted_at=NOW,
        )
        for entry in dataset["jobs"]
    ]
    labels = {f"https://evaluation.example/{entry['id']}": entry["label"] for entry in dataset["jobs"]}

    results = match_jobs(jobs, [profile], now=NOW)
    top_ten = results[:10]
    precision_at_ten = sum(labels[result.job_key] for result in top_ten) / min(10, len(results))

    assert len(results) == 10
    assert precision_at_ten >= 0.8
