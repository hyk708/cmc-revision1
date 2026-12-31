# CMC 1차 수정 전체 실험 설명서 (계획 · 진행 방법 · 커맨드 · 로그/아티팩트 위치)

> **문서 목적:** CMC 1차 수정(Submission ID **98212**)을 위해 수행한 **모든 실험의 설계 의도, 실행 환경, 절차·커맨드, 8개 번들 처리 방식, 로컬 및 RTX 5090 서버의 원본 로그·증거 경로**를 한곳에 정리한 백업 문서입니다. 교수님 미팅 질의응답, 리뷰어 답변서 작성, 향후 Public Repo 패키징 시 참조 원장으로 사용합니다.

---

## 1. 실험 전체 설계 지도 (왜 각 실험을 고안했는가)

우리 논문의 핵심 주장은 **"운영자가 실행 환경·로그·서명 키까지 모두 통제하는 상황에서, 기존 Observability/서명 로그만으로는 사후 조작·누락을 막을 수 없으며, 오프체인 계층 커밋먼트 + 온체인 접두 앵커링 + 3축 분리 검증으로 신뢰를 최소화한다"**입니다. 리뷰어 1·2의 지적을 정면으로 입증하기 위해 5개 축으로 실험을 구성했습니다.

| 실험 축 | 대응 리뷰어 지적 | 핵심 검증 목표 | 체인 / 모델 |
|---|---|---|---|
| **Exp 1. Legacy 8-Bundle 재검증** | R1 Major 4, R2 지적 3·4 | 구버전 `scope_close` `FALSIFIED` 버그 원인 규명 및 정책 인지형 검증기 정합성 (`8/8 V`, 다운그레이드 `8/8 I`) + Fig. 4a 8번들 구성·분산 공개 | Local Anvil / 초판 아카이브 (`N-01..04`, `F_A-01..04`) |
| **Exp 2. 6-Actor 7 E2E 시나리오 & 13 보안 단위 테스트** | R1 Major 3·5, Minor 3 | 3축 분리(`v_claim / v_hist / v_bind`), 후보 삽입 전체 튜플(`F/V/V`, `candidate_set_difference`), Table 6 7가지 적대적 유형 100% 커버, 스키마 단위 선택적 공개 감사 | Local Anvil / Mock + `Qwen/Qwen3.5-9B`, 오프라인 단위 테스트 |
| **Exp 3. Same-Key Rewrite 베이스라인 비교** | **R2 결론 필수요건**, R1 Major 2·3 | **동일 키 전체 재작성·단일 수정** 시 OTel(`V`)과 외부 기준 없는 서명 로그(`V`)는 속지만, 제안 방식은 `FALSIFIED` (`checkpoint_equivocation` / `prefix_root_mismatch`) 검출 | Local Anvil (3정책) + **Live Ethereum Sepolia** (Mock + `gpt-6.2-sol`) |
| **Exp 4. 3모델 Anvil $n=10$ 단계 분리 벤치마크** | R1 Major 5·6 | 로컬 1종 + 클라우드 2종 실모델을 오케스트레이터로 교체 실행해 **반복 분산(median/IQR/SD)**과 **`LLM / Rec+Ver / Anchor / Wall` 4단계 경계 분리** 입증 | Local Anvil / Mock(`n=10`) + `Qwen/Qwen3.5-9B` + `gemini-4-helium` + `gpt-6.2-sol` (각 3정책×10회 = 90회) |
| **Exp 5. Live Ethereum Sepolia (`11155111`) 종합 실증** | **R2 결론 필수요건**, R1 Major 6 | 운영자 통제 밖의 **실제 퍼블릭 합의 체인**에서 3정책 가스·확정 지연 스케일링(146 tx) + 3개 실모델 `scope_close`·Same-Key·발권 대체(56 tx) = **총 202 tx** 실측 및 1 wei 단위 대사 | **Ethereum Sepolia (`11155111`)**, 2-block confirmations |

---

## 2. 실행 환경 및 코드 버전

### 2.1 하드웨어·네트워크·소프트웨어 환경
- **로컬 워크스테이션 (macOS):** 코드 개발, 테스트 게이트, 논문 빌드, 오프라인 재검증 및 메트릭 동결.
- **실험 서버 (`5090`, SSH alias `5090`):** AMD Ryzen 9 9950X (16-core), 64 GB DDR5 RAM, NVIDIA GeForce RTX 5090 (32 GB VRAM), Ubuntu 26.04 LTS.
  - 로컬 오픈웨이트 모델: **`Qwen/Qwen3.5-9B`** (5090 SGLang 서빙, 로컬 프록시 `http://127.0.0.1:30000/v1`, `x-mas-call-context` 헤더 + bearer 토큰 인증).
  - 클라우드 모델 1: **`gemini-4-helium`** (유료 Google Gemini API, OpenAI-compatible endpoint, `--llm-omit-temperature`).
  - 클라우드 모델 2: **`gpt-6.2-sol`** (유료 OpenAI API, `--llm-omit-temperature`).
- **스마트 컨트랙트 & SDK 버전:**
  - 저장소: `/Users/nooyom/agent/verifiable-mas` (브랜치 `cmc-r1-revision`)
  - 실험 실행 커밋: `e22f19f0bacb8ebc81c3f73cf8168cf446b6d36d` (하네스 확장: `--llm-omit-temperature`, `StageTimings`, `--repetitions`, `--include-ticket-substitution`, `--reuse-scope-close-for-same-key`, `transient_retries` 기록)
  - 최종 동결·봉인 커밋: `19849edd7b41162c7d38b31a47ce663a9e002a99`
  - 컨트랙트: `contracts/src/IntegrityRegistry.sol` (Solidity `0.8.30`, `publishPackage(bytes32 taskKey, bytes32 packageDigest, bytes calldata proof)`)
  - 프로토콜 정합성: `tests/golden/thesis_v2_vectors.json` **37개 기준 벡터**에 대한 **14/14 골든 테스트** 통과 (원 구현 `mas-transcript-proof` 커밋 `8c84f7c`와 정합).
- **Ethereum Sepolia 온체인 식별자:**
  - `chain_id`: `11155111`
  - 배포 컨트랙트 주소: `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92` (Dec 23 배포 후 Dec 30 라이브 3모델 실험에서도 **동일 컨트랙트 재사용**, 배포 가스 0 추가)
  - `runtime_code_sha256`: `963a45a1951258cefc4bfba04c5977eee69abd052469c941c0944490eb440a76`
  - 배포 트랜잭션: `0x1ca325ffea73def4f80a21855bf70472fe4dd9a5091a69129ef42e9d834190a3` (블록 `12390415`)
  - 확정 기준: `--confirmations 2` (2-block confirmations)

### 2.2 6-Actor 테스트베드 구조
- **6개 행위자:** `orchestrator`, `search`, `source`, `booking`, `seller`, `inbox` (`seller`와 `inbox`는 시뮬레이션 서비스).
- **7개 스코프 / 총 79개 이벤트 (정상 카탈로그 실행 기준):**
  - `root`(15), `search`(12), `lookup`(9), `booking`(22), `issue`(7), `deliver`(7), `close`(7) = **79 events**.
- **3개 체크포인트 정책($K_s$):**
  - `per_event`: **79 tx** (모든 이벤트마다 앵커링)
  - `transition`: **53 tx** (스코프 개시·생명주기/도메인 진술·교환·종료 시 앵커링 + RFC 9162 일관성 증명)
  - `scope_close`: **7 tx** (스코프별 최종 종료 루트만 앵커링)

---

## 3. 실험별 진행 방법, 실행 커맨드 및 트러블슈팅 기록

### 3.1 Exp 1: Legacy 8-Bundle 재검증 (`N-01..04`, `F_A-01..04`)
- **방법:** 초판 1차 투고 프로토타입(`mas-transcript-proof`)의 8개 예약 번들(정상 4건 + 발권 대체 4건, 각 3개 스코프·36개 이벤트)에 대해:
  - 기존 Anvil `per_event` 트랜잭션 해시 대조 및 `scope_close`·`full_package` 콜데이터를 신규 로컬 Anvil 레지스트리에 재생해 가스/콜데이터 측정.
  - 수정된 정책 인지형 검증기(`VerifierTrust.checkpoint_policy`)로 `per_event`, `scope_close`, `scope_close_as_per_event` 3가지 조합 재검증.
- **버그 원인 & 수정 결과:** 구 프로토타입이 모든 정책에 `ExecutionOpen(n=1)` 체크포인트를 하드코딩해 정상 `scope_close`가 `FALSIFIED`로 오판됐던 오류를 수정 → 일치 정책에서 `per_event` **8/8 V** (`6,404,960` gas), `scope_close` **8/8 V** (`544,905` gas, **−91.5%**), 다운그레이드(`scope_close` 번들을 `per_event` 핀으로 검사) 시 **8/8 I** (`missing_checkpoint`).
- **8개 번들 공개 저장소 처리 현황:**
  - 현재 정제 리포트(`reproducibility/reports/legacy_8bundles_report.json`, 17.5 KB)에 8건 전부의 `package_digest`, `snapshot_sha256`, 판정 3종, 비용 4종, 분산 통계가 포함됨.
  - 초판 구 프로토타입 원시 JSON 자체는 구 스키마 및 크롤링 원문/로컬 경로 정제 이슈로 공개 repo에 넣지 않고 정제 리포트 + 37개 골든 벡터 + 6-actor 전체 재현 아카이브로 제공하는 방식(옵션 A)을 교수님 미팅 안건으로 상정.

### 3.2 Exp 2: 6-Actor 7 E2E 시나리오 & 13 보안 단위 테스트
- **E2E 7종 시나리오:** `normal` (V/V/V), `ticket-substitution` (F/V/V), `false-completion` (F/V/V), `concealment` (F/V/V), `candidate-injection` (F/V/V, `candidate_set_difference`), `history-tamper` (V/F/I), `scope-omission` (V/I/I).
- **13개 보안 단위 테스트 (`tests/verify/test_security_properties.py`):** Table 6의 7개 적대적 카테고리(이벤트 누락/종료 후 추가, 하위 스코프 누락/실 불일치, 이중 기록/동일 키 재작성, 키 변경/모호성, 재전송, 레지스트리 충돌/스냅샷 범위 이탈, 정책 하향/체크포인트 보류) + `trust_pin` 바인딩 전체 검증 (`13/13 passed`).
- **로컬 전체 게이트 실행 커맨드:**
  ```bash
  cd /Users/nooyom/agent/verifiable-mas
  ./scripts/verify_gate.sh          # Stage 0 무결성 + ruff + basedpyright + pytest 235개 + Foundry 3개 + Anvil E2E
  ./scripts/reproduce_paper.sh --offline  # 182개 파일 SHA-256 + 48/48 오프라인 vmas verify 재검증
  ```

### 3.3 Exp 3 & 4: 5090 Anvil 3모델 × 3정책 × $n=10$ (총 90회 실행)
- **설계:** `transport=tcp` (6개 프로세스 루프백 TCP 통신), `search_source=catalog`, `backend=anvil`, 3정책(`per_event,transition,scope_close`) × 10회 반복 = 모델당 30회, 3모델 총 **90회**.
- **실행 커맨드 패턴 (5090 서버 `~/agent/verifiable-mas`):**
  ```bash
  # 1) Local Qwen/Qwen3.5-9B (SGLang 프록시 인증 포함)
  uv run --locked python -m examples.flight_mas.bench \
    --llm-provider openai-compat --llm-base-url http://127.0.0.1:30000/v1 \
    --llm-model Qwen/Qwen3.5-9B --llm-api-key-env QWEN_PROXY_TOKEN \
    --llm-provider-registration /tmp/qwen-provider-reg.json \
    --search-source catalog --backend anvil --transport tcp \
    --policies per_event,transition,scope_close --repetitions 10 \
    --export-dir /tmp/cmc-live-exp/anvil/qwen35/policies \
    --out /tmp/cmc-live-exp/anvil/qwen35/bench.json

  # 2) Cloud gemini-4-helium (--llm-omit-temperature)
  uv run --locked python -m examples.flight_mas.bench \
    --llm-provider openai-compat --llm-base-url "$VMAS_CLOUD_BASE_URL" \
    --llm-model gemini-4-helium --llm-api-key-env VMAS_CLOUD_API_KEY \
    --llm-omit-temperature --search-source catalog --backend anvil --transport tcp \
    --policies per_event,transition,scope_close --repetitions 10 \
    --export-dir /tmp/cmc-live-exp/anvil/gemini4helium/policies \
    --out /tmp/cmc-live-exp/anvil/gemini4helium/bench.json

  # 3) Cloud gpt-6.2-sol (--llm-omit-temperature)
  uv run --locked python -m examples.flight_mas.bench \
    --llm-provider openai-compat --llm-base-url "$OPENAI_BASE_URL" \
    --llm-model gpt-6.2-sol --llm-api-key-env OPENAI_API_KEY \
    --llm-omit-temperature --search-source catalog --backend anvil --transport tcp \
    --policies per_event,transition,scope_close --repetitions 10 \
    --export-dir /tmp/cmc-live-exp/anvil/gpt62sol/policies \
    --out /tmp/cmc-live-exp/anvil/gpt62sol/bench.json
  ```
- **진행 중 해결한 환경 이슈 (기록 보존):**
  - `Qwen` 로컬 프록시 `HTTP 428 missing_or_invalid_call_context` → `provider.json`에서 `{context, logical_request_id}` 등록 파일 추출 + bearer 토큰 전달로 해결.
  - `gpt-6.2-sol` 및 `gemini-4-helium`의 `temperature=0.0` 거부 → `--llm-omit-temperature` 플래그 추가로 해결.
  - 무료 Gemini API 20 RPD 한도(`HTTP 429`) → 유료 API 키 교체 후 30/30 재시도 0회 완주.

### 3.4 Exp 5: Live Ethereum Sepolia (`11155111`, 총 202 tx)
1. **Part A — 3정책 비용 스케일링 + Mock Same-Key (Dec 23, 146 완료 평가 tx):**
   - `per_event`(79 tx) + `transition`(53 tx) + `scope_close`(7 tx) + `same_key_rewrite`(7 tx) = **146 tx** (블록 `12390433–12390732`, 대사 블록 `12390733`, 평가 수수료 `0.00005274 ETH`).
   - 배포 1 tx(블록 `12390415`) 및 중단된 초기 시도 3 tx는 평가 통계에서 제외하고 `deployment.json`에 투명 대사.
2. **Part B — 라이브 3모델 Sepolia 실증 (Dec 30, 56 완료 평가 tx, 기존 컨트랙트 재사용):**
   - **RPC 프루닝 이슈 해결:** 비아카이브 Sepolia RPC가 Dec 23 배포 블록(`12390415`) 시점의 `eth_getCode`를 프루닝해 오류가 발생했으나, 동일 배포 컨트랙트 `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92`를 유지하면서 `--from-block`만 현재 블록 직전(`head_block - 2`: `12440860`, `12440946`, `12440962`)으로 설정해 배포 가스 0으로 정상 완료.
   - **실행 구성 (단일 지갑 순차 실행으로 논스 충돌 원천 차단):**
     - **`gpt-6.2-sol` (42 tx):** `scope_close` $n=5$ (35 tx, 5/5 V/V/V) + Rep 1 스냅샷 재사용 Same-Key Rewrite (**0 extra tx**, 블록 `12440875`, OTel=V / Signed Log=V / Proposed=F) + `ticket-substitution` (7 tx, **F/V/V**, `ticket_mismatch`).
     - **`Qwen/Qwen3.5-9B` (7 tx):** `scope_close` $n=1$ (블록 `12440949–12440962`, V/V/V).
     - **`gemini-4-helium` (7 tx):** `scope_close` $n=1$ (블록 `12440965–12440978`, V/V/V).
   - **지갑 1 wei 정밀 대사 (블록 `12440979`):**
     - 실행 전 잔액: `99,940,190,893,634,895 wei` (`0.099940190894 ETH`)
     - 56 tx 수수료 합계: `22,207,668,234,212 wei` (`0.000022207668 ETH`)
     - 실행 후 잔액: `99,917,983,225,400,683 wei` (`0.099917983225 ETH`) — **오차 0 wei**, 일시 오류 재시도 **0회**.

---

## 4. 핵심 결과 수치 요약 (논문 Table 9–11 & Fig. 4 기준)

### 4.1 3모델 Anvil $n=10$ 단계별 지연 (median (IQR), ms; 90/90 V/V/V, 재시도 0회)

| 모델 | 정책 | LLM (ms) | Rec+Ver (ms) | Anchor (ms) | Wall (ms) | Median Gas |
|---|---|---:|---:|---:|---:|---:|
| Mock (ASGI) | `per_event` / `transition` / `scope_close` | 0.05 / 0.04 / 0.03 | 73.7 / 64.2 / 42.7 | 4,820.0 / 2,231.2 / 64.6 | 5,083.1 / 2,403.5 / 145.3 | 13.94M / 9.41M / 1.24M |
| `Qwen/Qwen3.5-9B` | `per_event` / `transition` / `scope_close` | 2,522.8 / 2,464.4 / 2,494.7 | 79.4 / 68.9 / 52.1 | 5,886.7 / 3,312.1 / 531.8 | 9,702.0 / 7,117.9 / 4,318.1 | 13.94M / 9.41M / 1.24M |
| `gemini-4-helium` | `per_event` / `transition` / `scope_close` | 1,871.7 / 1,741.5 / 1,828.7 | 78.9 / 72.8 / 52.0 | 5,839.7 / 3,202.5 / 548.0 | 8,904.2 / 6,196.7 / 3,659.5 | 13.94M / 9.41M / 1.24M |
| `gpt-6.2-sol` | `per_event` / `transition` / `scope_close` | 1,365.3 / 1,246.8 / 1,194.5 | 79.5 / 69.3 / 52.1 | 6,107.7 / 3,163.2 / 544.2 | 8,714.5 / 5,717.2 / 3,035.3 | 13.94M / 9.41M / 1.24M |

### 4.2 Live Ethereum Sepolia (`11155111`, 2 confirmations, ASGI)

| 구분 | tx | Gas | LLM (ms) | Rec+Ver (ms) | Anchor / Confirm (s) | Wall (s) | 판정 |
|---|---:|---:|---:|---:|---:|---:|---|
| Mock `per_event` (n=1) | 79 | 48,757,551 | — | — (verify 138 ms) | 2,066.6 (confirm) | 2,102.0 | V/V/V |
| Mock `transition` (n=1) | 53 | 32,763,700 (−32.8%) | — | — (verify 144 ms) | 1,400.4 (confirm) | 1,427.3 | V/V/V |
| Mock `scope_close` (n=1) | 7 | 4,306,411 (−91.2%) | — | — (verify 127 ms) | 158.5 (confirm) | 163.5 | V/V/V |
| `gpt-6.2-sol` 정상 `scope_close` (n=5, med) | 7×5 | 4,306,435 (IQR 12) | 1,550.7 (145.2) | 47.7 (2.8) | 186.4 (24.3) | 189.1 (24.3) | 5/5 V/V/V |
| `gpt-6.2-sol` Same-Key (Rep 1 재사용) | 0 | 0 | — | — | — | — | OTel=V, Log=V, **Prop=F** |
| `gpt-6.2-sol` `ticket-substitution` (n=1) | 7 | 4,306,435 | 2,355.9 | 47.9 | 198.5 | 201.9 | **F/V/V** |
| `Qwen/Qwen3.5-9B` 정상 `scope_close` (n=1) | 7 | 4,306,411 | 2,442.1 | 44.6 | 185.4 | 189.1 | V/V/V |
| `gemini-4-helium` 정상 `scope_close` (n=1) | 7 | 4,306,423 | 2,043.3 | 51.2 | 198.4 | 201.7 | V/V/V |

- **핵심 결론:** 로컬/클라우드 3개 LLM과 로컬 Anvil/퍼블릭 Sepolia 양쪽 체인을 통틀어 **오프체인 증거 기록+검증(`Rec+Ver`)은 43–80 ms (IQR 2–6 ms)로 불변**이며, 전체 지연은 라이브 LLM 호출(`1.2–2.5 s`)과 퍼블릭 체인 2-block 확정 대기(`185–199 s` for 7 `scope_close` txs)가 지배함을 정량 분리함.

---

## 5. 모든 로그 · 아티팩트 · 재현 파일 위치 전체 맵

### 5.1 로컬 마스터 아카이브 (`/Users/nooyom/agent/verifiable-mas/`)
- **통합 동결 지표 (단일 진실 원천):**
  - `/Users/nooyom/agent/verifiable-mas/reproducibility/cmc_metrics_frozen.json` (생성기: `scripts/freeze_cmc_metrics.py`)
  - SHA-256 매니페스트 (182개 정제 파일): `/Users/nooyom/agent/verifiable-mas/reproducibility/manifest.json`
- **신규 3모델 Anvil $n=10$ (90회, 9개 오프라인 검증 쌍):**
  - `/Users/nooyom/agent/verifiable-mas/reproducibility/anvil-3model-n10/{qwen35,gemini4helium,gpt62sol}/bench.json`
  - 각 모델 `policies/{per_event,transition,scope_close}/{bundle.json,trust.json,expected.json}`
- **신규 3모델 Live Sepolia (56 tx, 9개 오프라인 검증 쌍):**
  - 대사 기록: `/Users/nooyom/agent/verifiable-mas/reproducibility/sepolia-live-llm-11155111/reconciliation.json`
  - `gpt-6.2-sol`: `.../sepolia-live-llm-11155111/gpt62sol/{summary.json, policies/scope_close/rep_1..5/, same_key_rewrite/, ticket_substitution/}`
  - `Qwen/Qwen3.5-9B`: `.../sepolia-live-llm-11155111/qwen35/{summary.json, policies/scope_close/}`
  - `gemini-4-helium`: `.../sepolia-live-llm-11155111/gemini4helium/{summary.json, policies/scope_close/}`
- **기존 Dec 23 Sepolia 3정책 스케일링 (146 tx, 4개 쌍):**
  - `/Users/nooyom/agent/verifiable-mas/reproducibility/sepolia-11155111/{deployment.json, summary.json, policies/, same_key_rewrite/}`
- **보고서·단위 테스트·감사 JSON:**
  - `reproducibility/reports/legacy_8bundles_report.json` (초판 8개 번들 재검증)
  - `reproducibility/reports/bench_mock_n10.json` (Linux Mock ASGI Anvil $n=10$)
  - `reproducibility/reports/same_key_comparison_local.json` (Anvil 3정책 Same-Key 비교)
  - `reproducibility/reports/disclosure_audit.json` (스키마 단위 선택적 공개 감사)
  - `reproducibility/reports/security_properties_unit_tests.json` (13개 보안 단위 테스트 결과)
- **7종 E2E 시나리오 쌍:**
  - Mock: `reproducibility/scenarios/` (`suite.json`)
  - Qwen3.5-9B: `reproducibility/qwen35-5090/scenarios/` (`qwen35-5090/suite.json`)
- **참고(CMC 논문에서 제외한 구 J-KICS 폴더 — Phase 2 Public Repo 정리 대상):**
  - `reproducibility/bench.json` (Mac M4 $n=5$), `reproducibility/cloud-llm/` (구 `gemini-3.1`), `reproducibility/firecrawl-5090/` (단회 `393,600`), `reproducibility/qwen35-5090/bench.json` (구 $n=5$).

### 5.2 원격 RTX 5090 서버 (`ssh 5090`) 원본 수집 경로
- Anvil 3모델 $n=10$: `/tmp/cmc-live-exp/anvil/{qwen35,gemini4helium,gpt62sol}/`
- Live Sepolia 3모델 56 tx: `/tmp/cmc-live-exp/sepolia/{gpt62sol,qwen35,gemini4helium}/`
- 환경 변수 파일 (비밀키 포함, 절대 커밋·출력 금지): `~/.sepolia-cmc.env`, `~/.openai-cmc.env`, `~/.cloud-cmc.env`
- Qwen 로컬 프록시 설정: `/tmp/qwen-provider-reg.json`, `/home/islab/.local/share/mas-transcript-proof/deployments/run-20260930-smoke/provider/config/token`

### 5.3 오케스트레이션·빌드·감사 로그 (로컬 세션)
- 세폴리아 실행 로그 (`task-253` 49 tx, `task-300` 7 tx) 및 오프라인 재검증 로그 (`task-328`):
  - `/Users/nooyom/Library/Application Support/orca/agy-sessions/34cfb73fcb27359d2b6dcd8444e2739c/brain/ccc90edf-a0ce-4c45-a81d-0a58c5ee000b/.system_generated/tasks/`
- 독립 블라인드 감사 리포트:
  - `/Users/nooyom/Library/Application Support/orca/agy-sessions/34cfb73fcb27359d2b6dcd8444e2739c/brain/ccc90edf-a0ce-4c45-a81d-0a58c5ee000b/scratch/wave3-blind-audit-report.md`
- 논문 원본·백업·최종본:
  - 원본 (22쪽, 무수정): `/Users/nooyom/agent/paper/cmc_r1_original/`
  - 이전 33쪽 백업 (무수정): `/Users/nooyom/agent/paper/cmc_r1_v1_33p_backup/`
  - 현재 1차 수정본 (Clean 27쪽 / Tracked 29쪽): `/Users/nooyom/agent/paper/cmc_final/` (로컬 동기화: `/Users/nooyom/agent/cmc-revision1/paper/cmc_final/`)

---

## 6. 한 줄 오프라인 재현 명령어 (순수 CMC Public Repo 기준)

- **순수 CMC 공개 저장소 후보 (GitHub 업로드용, `f50de675`, 원격 없음):** `/Users/nooyom/agent/verifiable-mas-public/`
  - 리뷰어용 영문 실험 로그 & Sepolia 직접 검증 가이드: `/Users/nooyom/agent/verifiable-mas-public/reproducibility/EXPERIMENT_LOGS.md`
  - 실행 명령어 (CPU만 사용, 약 20초):
```bash
cd /Users/nooyom/agent/verifiable-mas-public
uv sync --locked --all-extras
./scripts/reproduce_paper.sh --offline
# 기대 출력:
# SHA-256 verified for 138 files
# Offline verification matched 36/36 evidence pairs
```
- **로컬 전체 아카이브 원본 (무수정 보존, 48쌍·182파일):** `/Users/nooyom/agent/verifiable-mas/` (`commit 19849ed`)
