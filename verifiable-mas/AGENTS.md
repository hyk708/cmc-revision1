# Verifiable MAS

Install with `uv sync --all-extras`. Run `./scripts/verify_gate.sh --stage 0`
for the core baseline. Use `./scripts/verify_gate.sh` for the integrated product.

Core owns wire types and cryptographic primitives. Keep framework adapters outside core.
Observe records private witnesses. Anchor publishes signed checkpoints.
Verify consumes offline evidence. CLI composes these layers. Examples consume the SDK.
Use the owned paths in `briefs/` for lane changes. Run the stage gate before merging.
Attach the command and observed output to each handoff.
After Stage 0, tests/golden/, tests/architecture/, core/, anchor/protocol.py,
anchor/snapshot.py and verify/models.py are locked for lane workers.
Check each lane's `git diff --name-only main...HEAD` against its brief.

Ask the coordinator before changing wire schemas, domain separators, dependencies,
locked assets or pushing remotely. The sibling mas-transcript-proof archive is read-only.
Escalate any task that would require writing there.
