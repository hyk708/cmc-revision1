import hashlib
from typing import Final

from .canonical import canonical_json
from .models import ExecutionPackage, PublicIntegrityProof, ScopeProof

MAX_PACKAGE_BYTES: Final = 64 * 1024 * 1024
PACKAGE_DOMAIN: Final = b"MAS/method-evidence-package/v2\x00"
SCOPE_DOMAIN: Final = b"MAS/method-scope-proof/v2\x00"


def scope_proof_bytes(proof: ScopeProof) -> bytes:
    _ = ScopeProof.model_validate(proof)
    validated = ScopeProof.model_validate_json(proof.model_dump_json(warnings="error"))
    return canonical_json(validated.model_dump_json().encode(), max_bytes=MAX_PACKAGE_BYTES)


def scope_proof_digest(proof: ScopeProof) -> str:
    return hashlib.sha256(SCOPE_DOMAIN + scope_proof_bytes(proof)).hexdigest()


def package_bytes(package: ExecutionPackage) -> bytes:
    for scope in package.scopes:
        _ = ScopeProof.model_validate(scope)
    validated = ExecutionPackage.model_validate_json(package.model_dump_json(warnings="error"))
    return canonical_json(validated.model_dump_json().encode(), max_bytes=MAX_PACKAGE_BYTES)


def package_digest(package: ExecutionPackage) -> str:
    return hashlib.sha256(PACKAGE_DOMAIN + package_bytes(package)).hexdigest()


def build_public_proof(package: ExecutionPackage) -> PublicIntegrityProof:
    return PublicIntegrityProof(package_digest=package_digest(package), package=package)


def public_proof_bytes(proof: PublicIntegrityProof) -> bytes:
    _ = package_bytes(proof.package)
    validated = PublicIntegrityProof.model_validate_json(proof.model_dump_json(warnings="error"))
    return canonical_json(validated.model_dump_json().encode(), max_bytes=MAX_PACKAGE_BYTES)
