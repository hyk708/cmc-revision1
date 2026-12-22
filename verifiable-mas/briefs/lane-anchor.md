# Anchor lane

Own src/verifiable_mas/anchor/{__init__,memory,evm}.py and tests/anchor/**.
Consume AnchorBackend, snapshot pin and core checkpoint encoding.
Deliver InMemoryAnchorBackend and EvmIntegrityRegistryBackend with Anvil round-trip tests.

Locked paths are tests/golden/**, tests/architecture/**, src/verifiable_mas/core/**,
src/verifiable_mas/anchor/{protocol,snapshot}.py and src/verifiable_mas/verify/models.py.
Check the branch diff against owned paths. Attach the observed output of
`./scripts/verify_gate.sh --stage 1` on integration.
