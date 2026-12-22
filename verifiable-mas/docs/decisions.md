# Decisions of 2026-12-09

- **1-A.** Anchor signed checkpoints with IntegrityRegistry.publishPackage. Keep execution packages and private openings off-chain.
- **2-A.** Separate services communicate over HTTP. The example supplies a replaceable LLM client and keeps Firecrawl inside examples/flight_mas.
- **3-B.** Export correlated OpenTelemetry logs and optional spans. Carry W3C traceparent across HTTP boundaries, outside signed event bytes.
- Verifier trust pins checkpoint policy (per-event by default) and the SHA-256 snapshot digest under MAS/chain-snapshot/v2 with a NUL terminator. Sort registrations by block and publication index and lowercase chain hex fields.
- Canonicalization uses the thesis integer JSON profile. The standards claim covers RFC 9162 §2.1 Merkle primitives. RFC 8785 JCS and the CT server protocol are outside that claim.
