"""Build reusable source searches from active profile requirements.

The planner emits normalized, stable query identities so a worker can schedule one shared search for
many equivalent profiles instead of making one external request per user.
"""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass

from .matching import SearchProfile


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value.strip().casefold())


@dataclass(frozen=True)
class PlannedQuery:
    source_id: str
    parameters: tuple[tuple[str, str], ...]
    profile_ids: tuple[str, ...]
    priority: int

    @property
    def id(self) -> str:
        payload = json.dumps([self.source_id, self.parameters], separators=(",", ":"), ensure_ascii=True)
        return hashlib.sha256(payload.encode()).hexdigest()


def plan_queries(profiles: list[SearchProfile], source_ids: list[str], *,
                 max_queries_per_source: int | None = None) -> list[PlannedQuery]:
    """Group profiles by title and location for each source, ordered by reuse and then stable identity."""
    groups: dict[tuple[str, tuple[tuple[str, str], ...]], set[str]] = defaultdict(set)
    for profile in profiles:
        if not profile.active:
            continue
        titles = profile.target_titles or ("",)
        locations = profile.locations or ("",)
        for source_id in sorted(set(source_ids)):
            for title in titles:
                for location in locations:
                    params = tuple(sorted((key, normalize(value)) for key, value in
                                          (("title", title), ("location", location)) if value.strip()))
                    groups[source_id, params].add(profile.id)
    plans = [PlannedQuery(source_id, params, tuple(sorted(ids)), len(ids))
             for (source_id, params), ids in groups.items()]
    plans.sort(key=lambda query: (-query.priority, query.source_id, query.parameters))
    if max_queries_per_source is None:
        return plans
    if max_queries_per_source < 0:
        raise ValueError("max_queries_per_source cannot be negative")
    counts: dict[str, int] = defaultdict(int)
    selected = []
    for query in plans:
        if counts[query.source_id] < max_queries_per_source:
            selected.append(query)
            counts[query.source_id] += 1
    return selected
