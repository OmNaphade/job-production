from datetime import UTC, datetime, timedelta

import pytest

from jobalert.collection import collect
from jobalert.matching import SearchProfile, candidate_profiles, match_job, match_jobs
from jobalert.models import Job, JobStatus, WorkMode
from jobalert.query_planner import plan_queries
from jobalert.sources.base import Source

NOW = datetime(2026, 12, 25, tzinfo=UTC)


def job(**kwargs):
    values = {
        "title": "Python Backend Engineer", "company": "Acme", "location": "Pune, India",
        "link": "https://jobs.example/42", "source": "greenhouse:acme", "external_id": "42",
        "posted_at": NOW - timedelta(hours=2), "extra": "Python FastAPI PostgreSQL",
        "skills": ["Python", "FastAPI"], "work_mode": WorkMode.REMOTE, "min_exp": 2,
        "salary_lpa": 12, "salary_currency": "INR",
    }
    values.update(kwargs)
    return Job(**values)


def profile(**kwargs):
    values = {"id": "profile-a", "user_id": "user-a", "name": "Backend", "target_titles": ("Python",),
              "required_skills": ("Python",), "preferred_skills": ("FastAPI",), "locations": ("Pune",),
              "work_modes": (WorkMode.REMOTE,), "min_experience": 1, "max_experience": 4,
              "min_salary": 8, "salary_currency": "INR"}
    values.update(kwargs)
    return SearchProfile(**values)


def test_matching_is_profile_specific_and_explainable():
    python_profile = profile()
    java_profile = profile(id="profile-b", user_id="user-b", target_titles=("Java",), required_skills=("Java",))
    matches = match_jobs([job()], [python_profile, java_profile], now=NOW)
    assert len(matches) == 1 and matches[0].profile_id == "profile-a"
    assert matches[0].user_id == "user-a" and matches[0].score > 70
    assert any("Python" in reason for reason in matches[0].reasons)


def test_eligibility_drops_exclusions_and_unknowns_remain_unknown():
    decision = match_job(job(company="Acme Staffing"), profile(excluded_companies=("staffing",)), now=NOW)
    assert not decision.eligible and decision.rejection_reason == "excluded company"
    missing = job(salary_lpa=None, salary="", min_exp=None)
    decision = match_job(missing, profile(), now=NOW)
    assert decision.eligible
    assert "Salary was not provided." in decision.result.reasons
    assert "Experience requirement was not provided." in decision.result.reasons
    assert missing.status is JobStatus.UNKNOWN


def test_profile_validation_and_candidate_selection():
    with pytest.raises(ValueError, match="at most 10"):
        profile(target_titles=tuple(str(i) for i in range(11)))
    assert candidate_profiles(job(), [profile(), profile(id="off", active=False)]) == [profile()]
    different = profile(target_titles=("Java Data Analyst",), required_skills=(), preferred_skills=())
    assert candidate_profiles(job(), [different]) == []
    close = profile(target_titles=("Python Backend Developer",), required_skills=(), preferred_skills=())
    assert candidate_profiles(job(), [close]) == [close]
    mismatch = profile(target_titles=("Java Data Analyst",), required_skills=(), preferred_skills=())
    assert not match_job(job(), mismatch, now=NOW).eligible


class FixedSource(Source):
    def __init__(self, name, records=(), error=None):
        self.name, self.records, self.error = name, records, error

    def fetch(self):
        if self.error:
            raise RuntimeError(self.error)
        return self.records


def test_collection_separates_empty_failure_and_deduplicates_occurrences():
    first = job()
    second = job(source="lever:acme", external_id="x2", extra="FastAPI", salary_lpa=None,
                 link="https://jobs.example/42?utm_source=mail")
    result = collect([FixedSource("greenhouse:acme", [first]), FixedSource("lever:acme", [second]),
                      FixedSource("empty"), FixedSource("broken", error="timeout")])
    assert len(result.jobs) == 1 and len(result.occurrences) == 2
    assert result.jobs[0].salary_lpa == 12 and "FastAPI" in result.jobs[0].extra
    reports = {report.source_name: report for report in result.reports}
    assert reports["empty"].error is None and reports["empty"].fetched == 0
    assert reports["broken"].error == "timeout"


def test_query_planner_reuses_equivalent_profile_queries_and_is_stable():
    profiles = [profile(id="a", target_titles=("Python Engineer",), locations=("Pune",)),
                profile(id="b", target_titles=(" python   engineer ",), locations=("pune",)),
                profile(id="c", target_titles=("Java Engineer",), locations=("Pune",))]
    plans = plan_queries(profiles, ["greenhouse", "lever"])
    equivalent = [q for q in plans if dict(q.parameters) == {"title": "python engineer", "location": "pune"}]
    assert len(equivalent) == 2
    assert all(q.profile_ids == ("a", "b") and q.priority == 2 for q in equivalent)
    assert plans == plan_queries(profiles, ["lever", "greenhouse"])
    assert len(plan_queries(profiles, ["greenhouse"], max_queries_per_source=1)) == 1
