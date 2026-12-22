# Observe lane

Own src/verifiable_mas/observe/** and tests/observe/**.
Consume core models and AnchorBackend.
Deliver WitnessStore, ScopeRecorder, decorators, two-sided HTTP capture and correlated OTel export.

Locked paths are tests/golden/**, tests/architecture/**, src/verifiable_mas/core/**,
src/verifiable_mas/anchor/{protocol,snapshot}.py and src/verifiable_mas/verify/models.py.
Check the branch diff against owned paths. Attach the observed output of
`./scripts/verify_gate.sh --stage 1` on integration.
