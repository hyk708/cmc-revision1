from pathlib import Path

import pytest
from pydantic import BaseModel

from verifiable_mas.core.canonical import CanonicalJsonError, canonical_json
from verifiable_mas.core.commitment import commit_bytes, verify_opening
from verifiable_mas.core.merkle import (
    consistency_proof,
    inclusion_proof,
    tree_root,
    verify_consistency,
    verify_inclusion,
)


class CanonicalCase(BaseModel):
    raw: str
    canonical_hex: str | None


class CommitmentCase(BaseModel):
    raw_hex: str
    opening_hex: str
    commitment: str


class TreeCase(BaseModel):
    leaves: tuple[str, ...]
    root: str
    inclusion: tuple[tuple[str, ...], ...]
    consistency: tuple[tuple[str, ...], ...]


class Vectors(BaseModel):
    source_commit: str
    canonical_json_cases: tuple[CanonicalCase, ...]
    commitment_cases: tuple[CommitmentCase, ...]
    merkle_cases: tuple[TreeCase, ...]


VECTORS = Vectors.model_validate_json(
    Path(__file__).with_name("thesis_v2_vectors.json").read_bytes()
)


def test_frozen_revision() -> None:
    assert VECTORS.source_commit == "8c84f7c0631fe7e5d50e3edf17a8dc4d840f1e3a"


@pytest.mark.parametrize("case", VECTORS.canonical_json_cases)
def test_canonical(case: CanonicalCase) -> None:
    if case.canonical_hex is None:
        with pytest.raises(CanonicalJsonError):
            _ = canonical_json(case.raw.encode())
    else:
        assert canonical_json(case.raw.encode()).hex() == case.canonical_hex


@pytest.mark.parametrize("case", VECTORS.commitment_cases)
def test_commitment(case: CommitmentCase) -> None:
    raw = bytes.fromhex(case.raw_hex)
    opening = bytes.fromhex(case.opening_hex)
    assert commit_bytes(raw, opening=opening).commitment == case.commitment
    assert verify_opening(case.commitment, raw, opening)


def test_all_prefixes_and_indices() -> None:
    assert tuple(len(case.leaves) for case in VECTORS.merkle_cases) == tuple(range(18))
    for size, case in enumerate(VECTORS.merkle_cases):
        leaves = tuple(bytes.fromhex(s) for s in case.leaves)
        assert tree_root(leaves) == case.root
        assert len(case.inclusion) == size and len(case.consistency) == size + 1
        for i, path in enumerate(case.inclusion):
            assert inclusion_proof(leaves, i) == path
            assert verify_inclusion(leaves[i], i, size, path, case.root)
            assert not verify_inclusion(b"x", i, size, path, case.root)
        for prefix, path in enumerate(case.consistency):
            assert consistency_proof(leaves, prefix) == path
            old_root = VECTORS.merkle_cases[prefix].root
            assert verify_consistency(prefix, size, old_root, case.root, path)
            assert not verify_consistency(prefix, size, old_root, case.root, (*path, case.root))
