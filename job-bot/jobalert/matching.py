"""Deterministic, profile-specific job eligibility and scoring.

This module is independent of collection, persistence, and notification delivery. Scores are
relative match scores (0-100), never probabilities of getting hired.
"""

import re
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .models import Job, JobStatus, WorkMode

ALGORITHM_VERSION = "rules-v1"
_GENERIC_TITLE_WORDS = {"engineer", "developer", "dev", "analyst", "specialist", "manager", "associate"}


def _terms(values: list[str]) -> tuple[str, ...]:
    return tuple(" ".join(value.casefold().split()) for value in values if value.strip())


def _contains(text: str, term: str) -> bool:
    return bool(re.search(rf"(?<![a-z0-9]){re.escape(term)}(?![a-z0-9])", text.casefold()))


def _title_matches(title: str, target: str) -> bool:
    if _contains(title, target):
        return True
    words = [word for word in re.findall(r"[a-z0-9]+", target.casefold()) if word not in _GENERIC_TITLE_WORDS]
    return bool(words) and all(_contains(title, word) for word in words)


@dataclass(frozen=True)
class SearchProfile:
    id: str
    user_id: str
    name: str
    target_titles: tuple[str, ...] = ()
    required_skills: tuple[str, ...] = ()
    preferred_skills: tuple[str, ...] = ()
    excluded_keywords: tuple[str, ...] = ()
    locations: tuple[str, ...] = ()
    work_modes: tuple[WorkMode, ...] = ()
    employment_types: tuple[str, ...] = ()
    preferred_companies: tuple[str, ...] = ()
    excluded_companies: tuple[str, ...] = ()
    min_experience: float | None = None
    max_experience: float | None = None
    min_salary: float | None = None
    max_salary: float | None = None
    salary_currency: str | None = None
    max_age_days: int | None = 30
    min_score: int = 0
    active: bool = True
    config_version: int = 1

    def __post_init__(self) -> None:
        if not self.id.strip() or not self.user_id.strip() or not self.name.strip():
            raise ValueError("profile id, user_id, and name are required")
        for label, values, limit in (("target_titles", self.target_titles, 10),
                                     ("preferred_skills", self.preferred_skills, 20),
                                     ("required_skills", self.required_skills, 20)):
            if len(values) > limit:
                raise ValueError(f"{label} supports at most {limit} entries")
        if self.min_experience is not None and self.min_experience < 0:
            raise ValueError("min_experience cannot be negative")
        if self.max_experience is not None and self.max_experience < 0:
            raise ValueError("max_experience cannot be negative")
        if (self.min_experience is not None and self.max_experience is not None
                and self.min_experience > self.max_experience):
            raise ValueError("min_experience cannot exceed max_experience")
        if not 0 <= self.min_score <= 100:
            raise ValueError("min_score must be between 0 and 100")


@dataclass(frozen=True)
class MatchResult:
    profile_id: str
    user_id: str
    job_key: str
    score: int
    reasons: tuple[str, ...]
    algorithm_version: str = ALGORITHM_VERSION
    profile_config_version: int = 1
    matched_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class MatchDecision:
    eligible: bool
    result: MatchResult | None = None
    rejection_reason: str | None = None


def candidate_profiles(job: Job, profiles: list[SearchProfile]) -> list[SearchProfile]:
    """Cheap candidate selection; profiles without a restrictive title/skill set remain candidates."""
    haystack = f"{job.title} {job.extra} {' '.join(job.skills)}"
    result = []
    for profile in profiles:
        if not profile.active:
            continue
        title_match = any(_title_matches(job.title, target) for target in profile.target_titles)
        skill_match = any(_contains(haystack, skill.casefold())
                          for skill in profile.required_skills + profile.preferred_skills)
        if (not profile.target_titles and not profile.required_skills and not profile.preferred_skills
                or title_match or skill_match):
            result.append(profile)
    return result


def match_job(job: Job, profile: SearchProfile, *, now: datetime | None = None) -> MatchDecision:
    """Apply profile hard constraints, then return a normalized and explainable score."""
    if not profile.active:
        return MatchDecision(False, rejection_reason="profile inactive")
    if job.status is JobStatus.CLOSED:
        return MatchDecision(False, rejection_reason="job closed")
    title = job.title.casefold()
    company = job.company.casefold()
    text = f"{job.title} {job.extra} {' '.join(job.skills)}".casefold()
    location = f"{job.location} {job.country or ''}".casefold()
    if any(_contains(title, term) for term in _terms(list(profile.excluded_keywords))):
        return MatchDecision(False, rejection_reason="excluded keyword")
    if any(_contains(company, term) for term in _terms(list(profile.excluded_companies))):
        return MatchDecision(False, rejection_reason="excluded company")

    title_hits = sum(_title_matches(title, term) for term in _terms(list(profile.target_titles)))
    if profile.target_titles and not title_hits:
        return MatchDecision(False, rejection_reason="title")
    required_hits = [skill for skill in profile.required_skills if _contains(text, skill.casefold())]
    if len(required_hits) != len(profile.required_skills):
        return MatchDecision(False, rejection_reason="required skills")
    if profile.locations and job.location.casefold() not in {x.casefold() for x in profile.locations} and not any(
        _contains(location, place.casefold()) for place in profile.locations
    ):
        return MatchDecision(False, rejection_reason="location")
    if profile.work_modes and job.work_mode not in profile.work_modes:
        return MatchDecision(False, rejection_reason="work mode")
    if profile.employment_types and (job.employment_type or "").casefold() not in {
        x.casefold() for x in profile.employment_types
    }:
        return MatchDecision(False, rejection_reason="employment type")
    if profile.max_experience is not None and job.min_exp is not None and job.min_exp > profile.max_experience:
        return MatchDecision(False, rejection_reason="experience")
    if profile.min_experience is not None and job.max_exp is not None and job.max_exp < profile.min_experience:
        return MatchDecision(False, rejection_reason="experience")
    if job.salary_lpa is not None:
        if profile.min_salary is not None and job.salary_lpa < profile.min_salary:
            return MatchDecision(False, rejection_reason="salary")
        if profile.max_salary is not None and job.salary_lpa > profile.max_salary:
            return MatchDecision(False, rejection_reason="salary")
        if (profile.salary_currency and job.salary_currency
                and profile.salary_currency.casefold() != job.salary_currency.casefold()):
            return MatchDecision(False, rejection_reason="salary currency")
    now = now or datetime.now(UTC)
    if profile.max_age_days is not None and job.posted_at is not None:
        posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
        if (now - posted).total_seconds() > profile.max_age_days * 86400:
            return MatchDecision(False, rejection_reason="posting age")

    # Factor policy matches the architecture weights; unknowns receive neutral 50 and are called out.
    title_score = 100 if not profile.target_titles else min(100, 65 + title_hits * 20)
    skill_terms = list(profile.required_skills + profile.preferred_skills)
    skill_score = 100 if not skill_terms else round(
        100 * sum(_contains(text, skill.casefold()) for skill in skill_terms) / len(skill_terms)
    )
    experience_score = _experience_score(job, profile)
    location_score = 100 if not profile.locations and not profile.work_modes else (
        100 if (not profile.locations or any(_contains(location, p.casefold()) for p in profile.locations))
        and (not profile.work_modes or job.work_mode in profile.work_modes) else 50
    )
    salary_score = _salary_score(job, profile)
    freshness_score = _freshness_score(job, now)
    score = round(title_score * .30 + skill_score * .30 + experience_score * .15
                  + location_score * .10 + salary_score * .10 + freshness_score * .05)
    reasons = []
    if title_hits:
        reasons.append("Job title matches your target roles.")
    if required_hits:
        reasons.append(f"Required skills match: {', '.join(required_hits)}.")
    preferred_hits = [skill for skill in profile.preferred_skills if _contains(text, skill.casefold())]
    if preferred_hits:
        reasons.append(f"Preferred skills match: {', '.join(preferred_hits)}.")
    if profile.locations and any(_contains(location, p.casefold()) for p in profile.locations):
        reasons.append("Location matches your preference.")
    if job.min_exp is None and profile.max_experience is not None:
        reasons.append("Experience requirement was not provided.")
    if job.salary_lpa is None and (profile.min_salary is not None or profile.max_salary is not None):
        reasons.append("Salary was not provided.")
    if not reasons:
        reasons.append("No profile preferences were supplied; score uses available job information.")
    result = MatchResult(profile.id, profile.user_id, job.link_key, score, tuple(reasons),
                         profile_config_version=profile.config_version, matched_at=now)
    if score < profile.min_score:
        return MatchDecision(False, rejection_reason="minimum score")
    return MatchDecision(True, result=result)


def _experience_score(job: Job, profile: SearchProfile) -> int:
    if job.min_exp is None or (profile.min_experience is None and profile.max_experience is None):
        return 50
    lower_ok = profile.min_experience is None or job.max_exp is None or job.max_exp >= profile.min_experience
    upper_ok = profile.max_experience is None or job.min_exp <= profile.max_experience
    return 100 if lower_ok and upper_ok else 0


def _salary_score(job: Job, profile: SearchProfile) -> int:
    if job.salary_lpa is None or (profile.min_salary is None and profile.max_salary is None):
        return 50
    return 100 if (profile.min_salary is None or job.salary_lpa >= profile.min_salary) and (
        profile.max_salary is None or job.salary_lpa <= profile.max_salary
    ) else 0


def _freshness_score(job: Job, now: datetime) -> int:
    if job.posted_at is None:
        return 50
    posted = job.posted_at if job.posted_at.tzinfo else job.posted_at.replace(tzinfo=UTC)
    age_days = max(0, (now - posted).total_seconds() / 86400)
    return max(0, round(100 * (1 - min(age_days, 30) / 30)))


def match_jobs(jobs: list[Job], profiles: list[SearchProfile], *, now: datetime | None = None) -> list[MatchResult]:
    """Match a shared job catalog against independent active profiles, with deterministic ordering."""
    matches = []
    for job in jobs:
        for profile in candidate_profiles(job, profiles):
            decision = match_job(job, profile, now=now)
            if decision.result is not None:
                matches.append(decision.result)
    return sorted(matches, key=lambda match: (-match.score, match.profile_id, match.job_key))
