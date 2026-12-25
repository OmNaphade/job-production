import pytest

from jobalert.source_policy import SourcePolicyError, validate_public_sources
from jobalert.sources import build_sources


def test_public_worker_accepts_only_reviewed_source_configuration():
    approved = {"sources": {"remote_boards": {"enabled": True, "boards": ["remoteok", "arbeitnow"]}}}
    validate_public_sources(approved)
    assert {source.name for source in build_sources(approved, production=True)} == {"remoteok", "arbeitnow"}


@pytest.mark.parametrize("sources, denied", [
    ({"linkedin": {"enabled": True, "searches": []}}, "linkedin"),
    ({"company_boards": {"enabled": True, "greenhouse": ["example"]}}, "greenhouse"),
    ({"adzuna": {"enabled": True}}, "adzuna"),
    ({"remote_boards": {"enabled": True, "boards": ["remotive"]}}, "remotive"),
])
def test_public_worker_rejects_unreviewed_or_unlicensed_sources(sources, denied):
    with pytest.raises(SourcePolicyError, match=denied):
        validate_public_sources({"sources": sources})


def test_disabled_unreviewed_sources_do_not_block_public_configuration():
    validate_public_sources({"sources": {"linkedin": {"enabled": False},
                                          "remote_boards": {"enabled": True, "boards": ["remoteok"]}}})
