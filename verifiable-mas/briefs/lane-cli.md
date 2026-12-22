# Cli lane

Own src/verifiable_mas/cli/**, src/verifiable_mas/__init__.py, tests/cli/** and scripts/verify_gate.sh.
Consume public core, observe, anchor and verification interfaces.
Deliver vmas Typer app, versioned JSON schemas, exit codes and real Anvil product gate.

Locked paths are tests/golden/**, tests/architecture/**, src/verifiable_mas/core/**,
src/verifiable_mas/anchor/{protocol,snapshot}.py and src/verifiable_mas/verify/models.py.
Check the branch diff against owned paths. Attach the observed output of
`./scripts/verify_gate.sh --stage 2` on integration.
