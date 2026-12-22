# Verify lane

Own src/verifiable_mas/verify/{__init__,history,binding,claims,engine}.py and tests/verify/**.
Consume core proofs, verify/models.py, CheckpointPolicy and snapshot pin.
Deliver offline verify_all, history verification, response binding and claim evaluation.

Locked paths are tests/golden/**, tests/architecture/**, src/verifiable_mas/core/**,
src/verifiable_mas/anchor/{protocol,snapshot}.py and src/verifiable_mas/verify/models.py.
Check the branch diff against owned paths. Attach the observed output of
`./scripts/verify_gate.sh --stage 1` on integration.
