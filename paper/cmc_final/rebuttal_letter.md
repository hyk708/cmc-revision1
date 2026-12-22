# Response to the Editor and Reviewers

**Computers, Materials & Continua (CMC) · Submission ID 98212 · Round 1 revision**

*Blockchain-Anchored Hierarchical Execution Evidence for Trust-Minimized Multi-Agent AI Systems*

Hoyun Kim and Heeyoul Kim

Dear Editor and Reviewers,

Thank you for identifying two issues central to the paper. Our original verifier incorrectly rejected honest histories under scope-closure checkpointing. Our evaluation also left open whether an operator holding the signing keys could replace an entire history. We corrected the verifier, rechecked the archived histories, and tested same-key replacement against a public Ethereum Sepolia registry. The revision distinguishes what an auditor can establish from a registered history, an independent observation, and the response the user received.

## Summary of major revisions

| Revision | Main change and evidence |
|:---------------------|:-------------------------------------------------------------|
| 1. Checkpoint policy | Corrected the execution-open check. All eight histories verified under each matching policy. All eight yielded `INSUFFICIENT` when the verifier required missing intermediate checkpoints. |
| 2. Same-key attacks | Compared OpenTelemetry (OTel), an unanchored signed log, and the proposed verifier on a full rewrite and a single edit under all three policies on Anvil and under scope closure on Sepolia (chain ID 11155111). |
| 3. Security analysis | Defined the adversary, specified the independent `trust_pin`, proved Propositions 1–3, and added 13 passing security tests. |
| 4. Residual trust | Identified the risks of missed capture, silent counterparties, key control, and a compromised registry view. |
| 5. Evidence and disclosure | Specified the encoding, cryptographic primitives, and registry contract. Audited the fields and metadata exposed by selective opening. |
| 6. Performance | Separated off-chain processing, deterministic runs, live local and cloud inference, and public confirmation. Reported dispersion for repeated measurements. |
| 7. Reproducibility | Prepared an MIT-licensed artifact with source code and sanitized logs. All 30 offline replays matched their expected results and all 114 indexed files passed SHA-256 checks. |

Section, table, figure, equation, and proposition numbers in our responses refer to the revision. Quotations retain the original numbering. We use **V**, **F**, and **I** for `VERIFIED`, `FALSIFIED`, and `INSUFFICIENT`. Unless otherwise indicated, a verdict triple lists claim consistency, history integrity, and response-byte binding, in that order.

## Response to the Editor

> Please ensure that references are cited in sequential order without any skipped serial numbers.

**Response:** We checked the order of first citation against the bibliography. All 56 entries are cited in sequence, with no skipped numbers.

**Changes in Revised Manuscript:** Citations throughout the manuscript and the References section.

## Point-by-point response to Reviewer 1

### Overall assessment

> The manuscript presents an architecture for auditing delegated multi-agent workflows. It combines signed boundary observations, per-scope Merkle-DAGs, salted off-chain payload commitments, blockchain-anchored checkpoints, and a verifier that reports separately on claim consistency, history integrity, and response-byte binding.
>
> The problem is timely, and the separation of these three verification questions is useful. The paper also makes a commendable effort to state its trust assumptions and acknowledge residual risks. However, the current evidence supports a prototype demonstration more than the broad security and practical claims made in the abstract and conclusion. The threat model, checkpoint-policy results, and evaluation need substantial clarification and strengthening.

**Response:** We have narrowed the empirical conclusions to a controlled travel-delegation case study with simulated seller and inbox services. The security analysis now states the conditions for each verdict. The experiments separately test those verdicts, the checkpoint policy, and the effect of giving the operator the original signing keys.

**Changes in Revised Manuscript:** Abstract, Section 1, Sections 3.1 and 3.5–3.6, Sections 4.1–4.6, and Sections 5–6.

### Major comment 1 — Contribution and prior work

> 1. Clarify the contribution and its relationship to prior work.
> The paper’s contribution appears to be the integration of hierarchical delegation scopes, counterpart observations, selective payload opening, and checkpoint anchoring. The manuscript should state more precisely which parts are novel and which are adaptations or combinations of existing mechanisms. Table 1 assigns categorical support levels to competing systems, but does not explain the criteria or provide enough evidence to make these comparisons persuasive. Please justify the classifications and compare the proposed architecture more directly with the related receipt, transparency-log, and blockchain-based systems discussed in Section 2.

**Response:** We now identify salted commitments, Merkle directed acyclic graphs (DAGs), RFC 9162 tree primitives, Ed25519 signatures, and the append-only registry as adopted mechanisms. The contribution is the verification procedure that combines them. An auditor follows parent declarations to the required child closures, checks reciprocal exchange commitments and policy-selected cumulative prefixes, and returns separate verdicts when evidence agrees, conflicts, or is missing.

Table 1 now applies five explicit tests to each cited specification. C1 asks whether an outsider's edit is detectable. C2 tests a replacement signed with the original keys. C3 requires closure of declared children. C4 requires checking selected bytes and their salt against a commitment. C5 asks whether a report can be checked against an independent outcome. Full support requires both a mechanism and a verification rule without operator custody. A narrower or conditional check earns partial support. An absent check receives no credit. Our own C5 rating is conditional because the counterpart must observe the outcome faithfully.

For example, Sello supplies witnessed receipts, Certificate Transparency checks consistency relative to tree heads, and Catena and EthIKS fix statements or directory updates by consensus. These checks leave the auditor to determine which delegated histories must be supplied. We also compare Agent Flight Recorder's epoch roots, A2A-CaseVerify's case dependencies, SC-A2A Gateway's grant and audit records, and zkAgent's single-agent transcript proofs. The 12 additions to the bibliography include these four 2026 systems and Wang et al.'s survey in *Transactions on Machine Learning Research* (2026), which identifies the gap in trace assurance.

**Changes in Revised Manuscript:** Section 1, Sections 2.1–2.4, Table 1, and References [15], [25], [30–31], [36–39], [42–43], [49], and [51].

### Major comment 2 — Trust assumptions and residual attacks

> 2. Align the security claims with the stated trust assumptions.
> The architecture relies on several trusted elements, including accurate counterpart observations, faithful user-side capture, independently retained task and key references, and authentic blockchain readback. These assumptions are important: signatures and checkpoints protect records after observation and registration, but do not establish that the initial observation was truthful or complete. Please specify which attacks remain possible when a recorder fails to capture an event, when a counterpart is unavailable, or when the operator controls the relevant signing keys. The claims that the architecture “eliminates reliance” on operator-controlled records should be qualified to reflect these limits.

**Response:** We withdrew the unqualified claim in the Abstract, Introduction, and Discussion. Under A1–A4, the protocol reduces dependence on the operator or a single custodian for preserving history. Table 4 identifies where that protection begins and what remains possible.

- A recorder can miss an off-band action, or an originator can sign an inaccurate observation. A signature authenticates the statement, and the ledger alone cannot reveal either capture fault.
- If the only decisive counterpart observation is unavailable, the affected claim is `INSUFFICIENT`. History can still be checked independently.
- An operator with the keys can change an unregistered suffix. Once a covering prefix is registered and independently retained, a conflicting re-signed history is `FALSIFIED`. More frequent checkpoints shorten the exposed interval.
- A pin preserves the view acquired by the controller. A compromised initial readback or a replaceable pin can defeat this safeguard.

**Changes in Revised Manuscript:** Abstract, Sections 1 and 2.4, Section 3.1 (A1–A4 and Tables 3–4), Section 3.4.6, and Section 5.

### Major comment 3 — Security properties and validation

> 3. Formalize and validate the verifier’s security properties.
> The paper defines verification rules and illustrates selected verdicts, but provides no formal security analysis establishing that the rules meet the stated objectives. Please define the adversary’s capabilities and the exact guarantees of each verdict, then analyze important cases such as omitted events, omitted child scopes, equivocation, key changes, replayed records, and conflicting registry entries. The authors should also clarify how the user-specified checkpoint set and the trusted key registry are fixed and authenticated before a dispute.

**Response:** Section 3.6 models a computationally bounded adversary controlling the operator's runtime, agent keys, storage, and submitted evidence. The adversary cannot replace the independent counterpart's key, the controller's retained references, the authenticated registry view, or the isolated verifier. Under the stated capture, reference, and cryptographic assumptions, the probability of accepting a false relation is at most negligible. Each proposition includes a proof.

- **Proposition 1** rules out a verified claim when an admissible, request-matched counterpart observation contradicts it. Missing decisive evidence leaves the comparison unresolved.
- **Proposition 2** covers changes to anchored prefixes, including same-key replacements, and completeness of declared descendants. A detectable conflict falsifies history. A gap or missing declared child alone makes it insufficient.
- **Proposition 3** binds received bytes to the sealed output given verified history and a valid opening. Byte equality can coexist with a false report.

Before execution, the controller fixes the context, actor keys, registry domain, and policy that determines the required checkpoint set as events occur. After confirmed readback, it pins the normalized snapshot and binds that digest and the fixed inputs into `trust_pin` using `TRUST_PIN_DOMAIN = b"MAS/verifier-trust/v2\x00"`. The auditor authenticates the independently retained pin before evaluating the bundle. Claim-specific context is authenticated separately. A pin supplied solely by the disputing operator would be inadequate.

Table 7 analyzes seven cases covering event omission, child omission, equivocation, key changes, replay, conflicting registrations, and policy downgrade. A registration beyond the snapshot height produces `ERROR`. All 13 tests in `tests/verify/test_security_properties.py` passed, including checks for conflicting registrations, an unpinned key, and all three policy downgrades.

**Changes in Revised Manuscript:** Sections 3.1 and 3.4.4–3.4.6, Section 3.5 (Eqs. (6)–(8) and Algorithm 1), Section 3.6 (Propositions 1–3 and Table 7), and Section 4.3.

### Major comment 4 — Checkpoint-policy inconsistency

> 4. Resolve the checkpoint-policy inconsistency.
> Section 3.5 says that missing required checkpoints should produce. In Section 4.4, however, scope-closure checkpointing returns  because the current verifier expects an execution-open checkpoint, even though the terminal roots match. The paper then says that coarser policies can be used if the verifier is configured to match them. Please implement and evaluate a verifier for each checkpoint policy, or otherwise explain the verdict semantics. As presented, the cost-versus-security comparison does not demonstrate that the cheaper policies achieve the claimed properties under a compatible verifier.

**Response:** We thank both reviewers for identifying this error. The review text available to us leaves two verdict names blank. Our original rule specified `INSUFFICIENT` for a missing required checkpoint, yet our scope-closure experiment reported `FALSIFIED` for an honest scope-closure history. **This was a bug in our original verifier.** Section 3.5.2 gives the corrected rule, and Section 4.5 reports the replay results.

During scope discovery, the verifier assumed that the first registered root checkpoint had tree size one and carried an `ExecutionOpen` statement. A terminal-only registration was present, so it reached this hardcoded test and triggered `execution_root_mismatch` even when its terminal root matched. The verifier mistook the absence of an intermediate registration for a contradiction.

The corrected verifier derives required boundaries from `VerifierTrust.checkpoint_policy`. It checks every prefix for `per_event`, designated lifecycle, domain, and exchange boundaries with consistency proofs for `transition`, and terminal roots for `scope_close`. With terminal anchoring, intermediate exchanges rely on off-chain links. The ledger establishes child closure before root closure but supplies no independent send-before-receive order for each transfer.

We rechecked the same eight archived histories with the original and terminal-only registration sets. The archived trust inputs support a reproducibility check. Independent custody in an actual dispute remains an assumption.

| Registrations supplied | Policy required | History result |
|:---------------------|:-----------------|:---------------------------------------|
| `per_event` | `per_event` | 8/8 `VERIFIED` |
| `scope_close` | `scope_close` | 8/8 `VERIFIED` |
| `scope_close` | `per_event` | 8/8 `INSUFFICIENT` (`missing_checkpoint`) |

The modern six-actor normal workflow also returned V/V/V under each matching policy on local Anvil and live Ethereum Sepolia (11155111). A demonstrable checkpoint conflict still takes precedence over a missing boundary.

**Changes in Revised Manuscript:** Sections 3.4.4 and 3.5.2 (Eq. (7)), Section 3.6 (Proposition 2 and Table 7), and Section 4.5 (Table 12 and Fig. 4).

### Major comment 5 — Evidence and reproducibility

> 5. Strengthen the experimental evidence and reproducibility.
> The evaluation uses a single travel-delegation scenario, simulated seller and inbox services, and controlled modifications of the resulting execution. This is useful as a proof of concept, but it does not establish robustness across independently operated agents and services or varied workflows. Please report the number of runs, variability, and exact procedure for each experiment. In the candidate-insertion case, report the complete verdict tuple, including the claim-consistency result, and explain precisely how the inserted item is detected. The source code and execution logs should be made available, or the manuscript should provide sufficient implementation detail for independent reproduction.

**Response:** We chose travel because the Airline tasks in τ-bench and the Travel tasks in AgentDojo illustrate structured handoffs with observable service outcomes. We designed our own cases to address the trace-assurance gap identified by Wang et al. We report no benchmark scores. The seller and inbox remain simulated. A new domain can reuse the history and binding checks, but its `v_claim` plugin must define the authoritative counterpart, request matching, and when an observation is complete.

Section 4.1 now separates controlled comparisons from repeated measurements. We ran each of seven scenarios once with local Qwen and once with the Mac mock selector. We also crossed four delivery conditions with five inbox evidence conditions. The cost and timing studies distinguish eight archived bookings, ten Linux and five Mac mock runs per policy, and five runs per live model and policy. We give the dispersion measures and public-chain sample sizes in our response to Reviewer 2, Comment 3.

**Candidate insertion.** The source signs a `candidate_set` statement for its offers $S_T$. The orchestrator signs the set $S_R$ it received for the same invocation and query. Both use HMAC-SHA256 with the same projection key to map normalized offer identifiers to comparable pseudonyms. Ed25519 authenticates each statement. After checking signatures, source and key identifiers, and query completeness, the plugin computes $S_R \setminus S_T$. The receiver's three identifiers included one absent from the source's two.

The complete result was **(`v_claim` = `FALSIFIED` [`candidate_set_difference`], `v_hist` = `VERIFIED`, `v_bind` = `VERIFIED`)**, with 79 registrations and CLI exit 2. In this test, the search agent inserted the offer before sealing its output. The verified history links the search result to the matching send and receive commitments. The signed sets expose the discrepancy. The binding verdict concerns the selected final booking response, so it cannot certify the offer set.

The artifact package contains the code, sanitized logs, and `reproducibility/cmc_metrics_frozen.json`. The *For Humans* and *For Agents* guides describe how to run `./scripts/reproduce_paper.sh --offline`. Replay matched all three expected verdicts and the exit code for 30/30 bundle–trust pairs, including negative cases. The archive also passed all 114 SHA-256 file checks.

**Changes in Revised Manuscript:** Sections 2.1 and 3.5.1 (Eq. (6)), Sections 4.1–4.2 (Tables 8–10), Sections 4.3–4.6, Section 5, and Data and Materials Availability.

### Major comment 6 — Performance boundaries

> 6. Narrow the performance claims.
> The latency experiment replays an archived session and reports millisecond-scale end-to-end times. It therefore measures replay and evidence-processing overhead, not the latency of a live LLM-driven workflow or confirmation on a public blockchain. Please describe the replay boundary more precisely and avoid generalizing these figures to live execution. The local-chain gas measurements should likewise be presented as prototype-specific, with the registry implementation and transaction assumptions stated.

**Response:** The original medians of 14.424, 56.000, and 160.127 ms measured deterministic replay of an archived session without recording, with off-chain recording, and with synchronous local Anvil publication, respectively. The original raw timing logs were not preserved in the released archive. We cannot reconstruct their dispersion. We now base the performance analysis on the archived stage timings of successful runs and separate four measurement boundaries.

1. **Off-chain evidence processing.** We timed recording and offline verification separately, excluding publication from recording. Adding the two durations within each live-model run before taking medians gave 51.144–79.964 ms across conditions.
2. **Deterministic execution with Anvil.** With a mock selector, Linux (*n* = 10 per policy) and Mac (*n* = 5) runs include orchestration, local publication, and verification. Linux median wall time ranged from 145.276 ms at closure to 5,083.114 ms with per-event publication.
3. **Live inference with Anvil.** Local `Qwen/Qwen3.5-9B` and cloud `gemini-3.1-flash-lite-preview` each ran five times per policy. Under `scope_close`, median model times were 2.520 s and 2.806 s, respectively. Two successful cloud calls took 23.10 and 27.75 s. The collector reported three transient retries across 15 successful cloud runs. Failed attempts and their durations are absent from the archive and excluded from the statistics.
4. **Public confirmation.** On Ethereum Sepolia (11155111), cumulative waits at `confirmations=2` ranged from 158.5 to 2,066.6 s for the normal runs. This measures a receipt-confirmation threshold. With 79 sequential publications, wall time was about 35 minutes, making this configuration unsuitable for interactive use.

For gas, each publication used one `publishPackage` call to `IntegrityRegistry.sol` per transaction. We count receipt gas and full input bytes, with deployment separate. Against `per_event`, the gas changes for `transition` and `scope_close` were **−32.5% and −91.1% on Anvil** and **−32.8% and −91.2% on Sepolia**. Sepolia totals were 3.48–3.50× the corresponding Linux mock Anvil medians. Per-event input also differed (119,964 versus 120,156 B, Anvil and Sepolia respectively). We report the observed ratios for this prototype without attributing them to a specific protocol upgrade.

**Changes in Revised Manuscript:** Abstract, Sections 3.4.5 and 4.1, Section 4.5 (Table 12 and Fig. 4), Section 4.6 (Table 13 and Fig. 5), and Sections 5–6.

### Minor comment 1 — Canonical encoding and domain separation

> 1. Please specify the canonical serialization and encoding rules used for events, receipts, commitments, and Merkle-tree leaves. Security depends on unambiguous encoding and domain separation.

**Response:** We specify compact UTF-8 JSON for structured records, recursive key sorting by Unicode code point, preserved array order, and rejection of duplicate keys, floating-point forms, and out-of-range integers. The admitted integers satisfy $|z| \leq 2^{63}-1$. We claim agreement with RFC 8785 only for the interoperable subset with ASCII field names and $|z| \leq 2^{53}-1$.

Table 6 lists 13 zero-terminated tags for the evidence, registry, and verifier formats. The implementation uses SHA-256 and Ed25519 (RFC 8032). A payload commitment includes a fresh 32-byte salt, a big-endian byte length, and the exact message bytes. Each cumulative tree leaf encodes an event and its signed receipt. RFC 9162 §2.1 supplies the single-byte prefixes `0x00` for leaves and `0x01` for interior nodes.

**Changes in Revised Manuscript:** Sections 3.4.1–3.4.4, Eqs. (1)–(5), Table 6, and Fig. 3.

### Minor comment 2 — Key lifecycle and scope binding

> 2. Clarify how public keys are registered, rotated, revoked, and bound to actors and execution scopes, including how key-registry changes are reflected in the verifier’s trusted snapshot.

**Response:** Actors enroll public keys with the controller over an authenticated channel before execution. The key registry binds each key to an actor and observer. The scope descriptor and the parent's declaration fix the authorized actor and key, and the verifier checks each receipt against them. The independently retained `trust_pin` binds the execution's registry and snapshot digest.

For a new execution the controller enrolls replacements, removes revoked keys, and pins the new registry. Historical audits retain the original key set. In the rotation test, an unpinned replacement child key produced `FALSIFIED` with `invalid_checkpoint_signature`. The prototype supports neither mid-execution rotation nor live revocation queries.

**Changes in Revised Manuscript:** Sections 3.3 and 3.4.6, Section 3.5.2, Table 7 (case 4), and Sections 4.3 and 6.

### Minor comment 3 — What selective disclosure reveals

> 3. The selective-disclosure measurements count bytes disclosed, but byte volume alone does not establish privacy. Please discuss what sensitive information may be exposed when an entire disputed payload is opened and whether finer-grained disclosure is possible.

**Response:** We agree that a small disclosure can identify a traveler. The revised audit distinguishes payload bytes, public projections, and structural metadata.

- In each audited six-actor bundle, the booking opening disclosed **138 B** from **1/79 events** (1.27%). The fields were `delivered`, `document_id`, and `ticket_id`. Unopened witness lengths are absent, so the event fraction cannot be interpreted as a byte fraction.
- The search comparison opened **0 B** of raw search payloads. The public HMAC-SHA256 projections occupied 2,874 B for the normal case, 2,941 B for insertion, and 3,284 B for Firecrawl. They reveal set sizes and which pseudonyms coincide or differ.
- In the legacy bundles, the distinct booking report accounted for **4,060/58,908 B (6.89%)** in normal runs and **4,032/58,756 B (6.86%)** in ticket substitutions. The external user receipt and approval were counted separately. Itineraries, fares, approval history, and free text that could contain contact details can be exposed.

Opening a raw search witness could reveal query URLs or page contents. Even without openings, the chain exposes actor and scope links, counts, and timing. Field-level Merkle commitments require agreed paths and encodings. Similarly, SD-JWT-style disclosure requires the issuer to separate attributes in advance. A zero-knowledge virtual machine could prove a predicate over a committed payload at additional proving cost. We have not benchmarked these alternatives.

**Changes in Revised Manuscript:** Sections 3.4.2 and 3.4.5, Section 4.4 (disclosure audit and field-level and zero-knowledge alternatives), and Sections 5–6.

### Minor comment 4 — Guarantees and observations

> 4. Please distinguish more consistently between properties demonstrated by the prototype and properties guaranteed by the protocol under its assumptions.

**Response:** Section 5 now distinguishes “Protocol guarantees under A1–A4” from “Properties demonstrated by the prototype.” For example, a registered history can verify even when the reported ticket conflicts with the seller's signed observation. Proposition 2 concerns the registered history. Proposition 1 explains why the claim fails. Whether an independently operated seller would capture every relevant outcome remains outside this case study.

**Changes in Revised Manuscript:** Abstract, Section 1, Section 3.6 (Propositions 1–3), Sections 4.1–4.6, the separate discussions of protocol guarantees and prototype results in Section 5, and Section 6.

## Point-by-point response to Reviewer 2

### General assessment

> The paper proposes a blockchain-anchored audit architecture for delegated multi-agent AI systems. Signed boundary observations are organized into per-scope Merkle-DAGs, private payloads are kept off-chain behind salted commitments, and cumulative checkpoints are anchored on a blockchain registry. A third-party verifier returns separate verdicts for claim consistency, history integrity and response-byte binding. Also, the approach is demonstrated on a travel-delegation prototype.
>
> The topic is ok and the design is carefully thought through. The trust assumptions are stated explicitly, the related work is recent and well summarized in Table 1, and separating the three verdicts shows clearly that a valid execution history does not make an agent's report true.

**Response:** Thank you for highlighting the distinction between a valid history and a truthful report. We use that distinction throughout the revision, particularly in the contrast between a false ticket report recorded faithfully and a later change to a registered history.

**Changes in Revised Manuscript:** Abstract, Sections 1 and 3.5, Sections 4.2–4.3, and Section 5.

### Comment 1 — Same-key rewriting and signed logs

> However, the evaluation does not test the property that distinguishes the proposal from existing signed logs. Resistance to same-key full-history rewriting is only argued. In Section 4.3.1, the substituted history comes from a foreign execution with different keys, and the paper does not state whether the edited commitment was re-signed under the original key.

**Response:** The earlier foreign-execution test used different keys and could establish only that a substitution violated the expected execution binding. We now test the stronger adversary directly. From one honest anchored execution per configuration, we construct the following submissions.

- In `Scenario.SAME_KEY_REWRITE`, the operator regenerates the complete DAG with a different reported ticket and re-signs every event and checkpoint using the original Ed25519 private keys. The comparison records `same_public_keys=true` and `root_hashes_differ=true`.
- In `same-key-single-edit`, the operator changes one fare-decision commitment, rebuilds the DAG, and re-signs the affected records and checkpoints with the same keys. The ticket still matches the seller's observation. This control isolates history detection from claim detection.

With identical admitted observations and the same claim rule, OTel, signed receipts, a linear signed log, and our package gave identical claim verdicts. The rewrite experiment asks a separate question about history. OTel checks unsigned trace structure and identifiers. The Signed Log baseline checks signatures, DAGs, signed prefixes, declared children, disclosures, and the execution seal. Neither baseline has an independently retained earlier copy. The proposed verifier also checks the submission against the fixed registry snapshot.

| Submission | OTel history | Signed Log history | Proposed history | Proposed claim | Proposed binding |
|:----------------|:---------:|:-----------:|:-----------:|:-----------:|:-----------:|
| Original | V | V | V | V | V |
| Full rewrite | V | V | **F** | F | I |
| Single edit | V | V | **F** | V | I |
| Declared scope withheld | V | I | I | V | I |

The matrix held under `per_event` (79 registrations), `transition` (53), and `scope_close` (7) on Anvil, and against the separate live `scope_close` reference on Sepolia (7). Only the original history was published. The operator generated the competing submissions off-chain. For scope omission we withheld the search proof while retaining the original OTel records.

For both edits, a replacement checkpoint conflicted with the registered checkpoint at the same scope and size (`checkpoint_equivocation`). Restoring the original checkpoints while keeping the edited events in `original_checkpoints_replay` produced `prefix_root_mismatch`. Both checks falsified history. An independent collector retaining the original trace or signed root would give the baselines a different basis for comparison.

**Changes in Revised Manuscript:** Sections 2.2 and 3.6 (Proposition 2 and Table 7), Section 4.3 (Table 11 and the two diagnostic checks), and Section 5.

### Comment 2 — Independent consensus beyond Anvil

> All anchoring runs on a local Anvil node, which has no independent consensus and therefore cannot provide a reference outside the operator's control.

**Response:** Local Anvil provides no independent consensus. We deployed `IntegrityRegistry.sol` on the public Ethereum Sepolia testnet (`chain_id=11155111`) and used that registry for one normal execution per policy and a separate scope-closure rewrite comparison. The client used `confirmations=2`.

- **Registry** [0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92](https://sepolia.etherscan.io/address/0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92)
- **Deployment transaction** [0x1ca325ffea73def4f80a21855bf70472fe4dd9a5091a69129ef42e9d834190a3](https://sepolia.etherscan.io/tx/0x1ca325ffea73def4f80a21855bf70472fe4dd9a5091a69129ef42e9d834190a3)
- **Block range** 12390415 (deployment) through 12390732 (last transaction), with balance reconciliation at 12390733.

The table separates cumulative confirmation time from the wall time of each run. The same-key comparison used a separate set of seven terminal registrations.

| Sepolia run | Tx | Input (B) | Gas | Confirmation (s) | Wall (s) |
|:-------------------|----:|----------:|------------:|--------------:|----------:|
| `scope_close` | 7 | 10,076 | 4,306,411 | 158.484 | 163.522 |
| `transition` | 53 | 82,772 | 32,763,700 | 1,400.402 | 1,427.303 |
| `per_event` | 79 | 120,156 | 48,757,551 | 2,066.607 | 2,101.997 |
| Same-key comparison | 7 | 10,076 | 4,306,435 | 172.659 | 177.049 |
| **Completed evaluation** | **146** | **223,080** | **90,134,097** | **3,798.152** | **3,870.965** |

We verified **146/146** evaluation transaction records against the archived Sepolia snapshots by transaction hash, block number, and block hash. The completed runs cost 0.00005274 testnet ETH. Deployment used 2,243,020 gas and 1,344 B of input. Including deployment and three writes from an interrupted initial run, total spend was 0.00005981 ETH, leaving 0.04994019 ETH. We exclude those earlier writes from the comparison. Their confirmation times were unavailable.

All **4/4** offline CLI replays matched expectations. The three normal runs returned V/V/V (exit 0). The full rewrite returned F/F/I in manuscript order (claim, history, binding), which the replay script prints as F/I/F (history, binding, claim) with exit 2. The public ledger supplies independent ordering. The shared launcher still provisioned the actors and exported trust inputs, so these replays cannot establish independent key or pin custody across organizations.

**Changes in Revised Manuscript:** Sections 3.4.5–3.4.6, Sections 4.1 and 4.3 (Table 11), Sections 4.5–4.6 (Tables 12–13 and Figs. 4–5), and Section 5. The artifact provides the transaction records in `reproducibility/sepolia-11155111/summary.json` and the earlier spend in `deployment.json` in the same directory.

### Comment 3 — Scenario scope, repetitions, and dispersion

> The experiments are a small set of deterministic test cases in a single scenario, and the number of runs, the composition of the "eight bundles" in Fig 4 and any measure of dispersion are not reported.

**Response:** The eight legacy bundles comprise four unmodified bookings (`N-01` through `N-04`) and four ticket substitutions (`F_A-01` through `F_A-04`). We checked the archived proof digests, matched per-event receipts to their signed calldata, and replayed the terminal calls on a fresh deployment. The full-package control published the public proof once after execution. These comparisons use the same eight bookings.

For modern normal runs we cycled through the three policies, using a fresh local registry per run. Each policy has ten Linux mock runs, five Mac mock runs, five local Qwen runs, and five cloud Gemini runs. For each repeated measurement the frozen data report *n*, median, interquartile range (IQR, using inclusive quartiles), mean, sample standard deviation (SD), minimum, and maximum. Tables 12 and 13 give gas and timing summaries. For example, the following are complete wall-time summaries for `scope_close` with local Anvil, in milliseconds.

| Selector | *n* | Median | IQR | Mean | SD | Min–max |
|:---------|---:|----------:|-----------:|-----------:|-----------:|:---------------------|
| Linux mock | 10 | 145.276 | 11.928 | 155.868 | 29.183 | 136.997–236.081 |
| Mac mock | 5 | 135.004 | 0.360 | 135.235 | 1.023 | 134.415–137.006 |
| Qwen | 5 | 4,298.268 | 193.830 | 4,352.194 | 111.453 | 4,249.013–4,482.537 |
| Gemini | 5 | 4,632.962 | 22,201.057 | 12,915.649 | 13,185.387 | 2,732.996–29,496.008 |

With one Sepolia run per condition, we cannot estimate between-run variability. The seven scenario rows test controlled interventions within one workflow.

We also checked two Gemini bookings under `transition`. The normal and ticket-substitution cases returned V/V/V and F/V/V respectively, with 53 checkpoints each. In a separate live Firecrawl search of Google Flights, Qwen selected an offer from five distinct ICN–TAK fares. That case returned V/V/V with 53 checkpoints. These checks vary the selector and data source within travel. The Airline tasks of τ-bench and Travel tasks of AgentDojo motivate the workflow. Wang et al.'s trace-assurance gap motivates the audit question. The simulated seller and inbox limit generalization to independent services.

**Changes in Revised Manuscript:** Sections 4.1–4.2 (Tables 8–10), Sections 4.5–4.6 (Tables 12–13 and Figs. 4–5), and Sections 5–6.

### Comment 4 — The original scope-closure verdict

> In Section 4.4.1, the honest baseline executions anchored only at scope closure are classified as FALSIFIED, although Section 3.5.2 states that a missing required checkpoint yields INSUFFICIENT. The authors should explain this discrepancy.

**Response:** Thank you for catching the discrepancy, also raised by Reviewer 1. The original implementation wrongly interpreted the first available root registration as an execution-opening checkpoint. The terminal checkpoint therefore failed an inapplicable size and statement check. Its root matched. The resulting `FALSIFIED` verdict was our implementation error.

We now check the boundaries required by `VerifierTrust.checkpoint_policy`. On all eight archived bundles, matching `per_event` and matching `scope_close` each gave **8/8 `VERIFIED`** for history. When `per_event` was required but only `scope_close` registrations were supplied, the result was **8/8 `INSUFFICIENT` with `missing_checkpoint`**. The substituted-ticket bundles pass the history check because they faithfully preserve the substitution. That verdict says nothing about agreement with the seller.

**Changes in Revised Manuscript:** Sections 3.4.4 and 3.5.2 (Eq. (7)), Section 3.6 (Table 7, case 7), and Section 4.5 (reconciliation, Table 12, and Fig. 4).

### Comment 5 — Primitives, contract, proofs, and code

> The concrete hash function, signature scheme and registry contract are not specified, the verdict rules have no formal security argument (formal verification is left for future work), and the code is only available on request.

**Response:** We specify SHA-256, Ed25519 (RFC 8032), the integer-only canonical JSON profile, 13 domain tags, and the RFC 9162 §2.1 Merkle construction. The transaction broadcaster's secp256k1 key authorizes transactions only. The verifier authenticates actors under their enrolled Ed25519 keys.

The permissionless, append-only `IntegrityRegistry.sol` contract (Solidity 0.8.30) accepts `publishPackage(bytes32 taskKey, bytes32 packageDigest, bytes calldata proof)`. It stores the submitter, task key, package digest, SHA-256 digest of the proof, and block number, and emits the proof in `PackagePublished`. Auditors check the pinned chain ID, contract address, and runtime code digest, then verify canonical bytes and actor signatures off-chain. A publisher cannot overwrite an earlier entry.

Section 3.6 contains proofs of Propositions 1–3 and the seven-case analysis in Table 7. The 13 automated tests complement those arguments. Machine-checked verification remains future work.

We replaced availability “upon reasonable request” with an MIT-licensed artifact package containing the source, contract, tests, sanitized logs, frozen metrics, and offline replay material. The *For Humans* and *For Agents* instructions cover all 30 evidence pairs. The permanent public repository URL will be finalized at the camera-ready stage.

**Changes in Revised Manuscript:** Sections 3.4–3.6 (Tables 6–7, Algorithm 1, and Propositions 1–3), Sections 4.1 and 4.3, Section 6, and Data and Materials Availability.

### Concluding requirement

> Overall, the paper offers a good architecture, but the evaluation needs to test same-key rewriting on an independent chain, and the FALSIFIED verdicts for honest executions need to be explained, before the claims can be considered supported.

**Response:** We addressed both conditions directly.

- **Independent-chain test completed.** Against the public Sepolia registrations identified in Comment 2, both same-key edits passed the two unanchored checks and failed the anchored history check. The deployment hash and the seven comparison transaction hashes can be checked against the public registry. The latter are listed under `same_key_rewrite.transactions` in the Sepolia summary.
- **Honest-history verdict corrected.** The hardcoded opening check was removed. The archived `legacy_8bundles_report.json` records 8/8 verified histories for each matching policy and 8/8 insufficient histories for the stricter mismatch.

**Changes in Revised Manuscript:** Sections 3.5.2 and 3.6 (Proposition 2), Sections 4.1, 4.3, and 4.5 (Tables 11–12 and Fig. 4), and Sections 5–6.

Thank you for the opportunity to revise our manuscript.

Sincerely,

Hoyun Kim and Heeyoul Kim
