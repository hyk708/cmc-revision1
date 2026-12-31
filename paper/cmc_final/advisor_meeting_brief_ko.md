# CMC 1차 수정 교수님 보고·논의 브리핑 (Submission ID 98212)

> **문서 용도:** Tracked Version 최종 초안(`cmc-final-tracked.pdf`, 30쪽)과 순수 CMC 공개 저장소 후보(`/Users/nooyom/agent/verifiable-mas-public/`)를 교수님께 공유드리기 전, **0→1→2→3→4→5 순서로 전체 맥락을 정리한 미팅 브리핑**입니다. (제출 마감: **2027-01-04**, *before 04 Jan 2027*)
>
> **함께 보는 파일 (Step 2 최종 반영 완료):**
> - 변경 표시본 (Tracked, **30쪽**, Abstract·Data Availability·Option C 포함): `/Users/nooyom/agent/paper/cmc_final/cmc-final-tracked.pdf`
> - 수정본 (Clean, **28쪽**, 경고·Overfull 0건, 원문 529/563줄 94.0% 보존): `/Users/nooyom/agent/paper/cmc_final/cmc-final.pdf`
> - 순수 CMC 공개 저장소 후보 (로컬 단일 커밋 `f50de675`, `36/36` 오프라인 재검증·`237` pytest·`7` Foundry 통과): `/Users/nooyom/agent/verifiable-mas-public/`
> - 리뷰어용 영문 실험 로그·Sepolia 직접 검증 가이드: `/Users/nooyom/agent/verifiable-mas-public/reproducibility/EXPERIMENT_LOGS.md`
> - 한국어 전체 실험 설명서: `/Users/nooyom/agent/paper/cmc_final/experiment_guide_ko.md`
> - 19건 심사 의견 1:1 상세 매핑표: `/Users/nooyom/agent/paper/cmc_final/revision_changelog_ko.md`

---

## 0. 원래 초판(22쪽) 내용 한눈에 복기

- **출발 문제의식:** AI 멀티에이전트(MAS)에 외부 작업(예: 항공권 검색·예약)을 위임하면, 기존 OTel 같은 도구는 **관측성(Observability)**만 제공할 뿐 **검증가능성(Verifiability)**은 제공하지 못한다. 즉, **로그·서명 키를 쥔 운영자가 나를 속이고 유리한 이력만 남기거나 다시 서명하면** 사용자나 제3자는 속수무책이다.
- **초판이 제안한 해법:**
  1. 에이전트·서비스 경계 관측치를 서명된 이벤트로 기록하고, 스코프별 **Merkle-DAG**로 의존성·종료(closure)와 하위 스코프 선언(child declaration)을 묶는다.
  2. 민감한 원문 페이로드는 온체인에 올리지 않고 **솔트(32B) 커밋먼트** 뒤에 오프체인 보관하며, 분쟁 경계만 **선택적 공개(selective disclosure)**한다.
  3. 누적 Merkle 루트 체크포인트를 블록체인 레지스트리에 앵커링해 운영자 통제 밖의 기준을 둔다.
  4. 제3자 오프라인 검증기가 **주장 일관성($v_{\mathrm{claim}}$) · 이력 무결성($v_{\mathrm{hist}}$) · 응답 바이트 바인딩($v_{\mathrm{bind}}$)** 3개 축을 분리 판정(`VERIFIED / FALSIFIED / INSUFFICIENT / ERROR`)한다.
- **초판 실험 구성 (22쪽 기준):**
  - RTX 5090 로컬 환경에서 LangGraph + Qwen3.5-9B + Firecrawl(Google Flights)로 `ICN→TAK` 항공권(`KRW 236,700`) 여행 위임 프로토타입 실행 (판매자·수신함은 모의 서비스).
  - 로컬 Anvil 단일 노드에서 3축 분리(발권 대체, 수신함 5가지 증거 조건, 후보 삽입, OTel 비교), 변조·누락, 선택적 공개(`7,659 B / 0.035%`), 정책별 가스(8개 번들 `full_package / per_event / scope_close`), 결정론적 세션 리플레이 지연(`14.4 / 56.0 / 160.1 ms`)을 시연.
- **초판의 실제 약점 4가지 (리뷰어가 정확히 찌른 지점):**
  1. **핵심 차별점 미검증:** "운영자가 같은 서명 키로 이력 전체를 다시 써도 막는다"고 주장만 했지, 실제 **동일 키 재작성(same-key rewrite)** 실험을 안 했고(다른 키의 외부 실행으로 대체함), 체인도 **로컬 Anvil**만 써서 운영자 외부 합의를 못 보였다.
  2. **내부 모순 버그:** §3.5.2에서는 체크포인트 누락 시 `INSUFFICIENT`라 해놓고, §4.4.1에서는 정직한 `scope_close` 실행에 `FALSIFIED`가 나왔는데 이유를 설명하지 않았다.
  3. **형식 명세·보안 증명·통계 부족:** 구체적 해시/서명/직렬화/컨트랙트/키 생애주기 명세와 형식 보안 논증이 없고, 반복 횟수·분산(IQR/SD)·8개 번들 구성이 빠졌으며, 로컬 리플레이 ms 수치를 실서비스 성능처럼 읽히게 적었다.
  4. **과장 표현 & 코드 비공개:** `"eliminates reliance"` 같은 과장 표현이 있었고, 코드는 "요청 시 제공"으로만 되어 있었다.

---

## 1. 에디터·리뷰어 지적 핵심 요약 (총 19건)

| 출처 | 핵심 지적 (왜 Major Revision이 나왔는가) |
|---|---|
| **Editor 1** | 본문 첫 인용 기준 **참고문헌 순번 누락/건너뜀 절대 금지**. |
| **Reviewer 1** *(Major 1–6, Minor 1–4)* | ① 기존 기법 vs 독창적 통합 구분 & Table 1 분류 기준 정당화<br>② 신뢰 가정(A1–A4) 실패 시 남는 공격면 명시 + `eliminates reliance` 완화<br>③ 공격자 역량·판정 보장 형식화 + 7가지 적대적 사례 분석 + 분쟁 전 정책/키 고정 절차<br>④ §3.5(`INSUFFICIENT`) vs §4.4(`scope_close` `FALSIFIED`) 모순 해결<br>⑤ 실행 횟수·분산·절차·후보 삽입 전체 튜플·재현성(코드/상세 명세) 보강<br>⑥ 리플레이 지연 경계 명확화(라이브 LLM/퍼블릭 체인으로 일반화 금지) + 로컬 가스 한계 명시<br>*(Minor 1–4)* 정규 인코딩·도메인 분리, 키 등록/교체/폐기, 선택공개 바이트 외 민감정보 논의, 프로토콜 보장 vs 프로토타입 시연 구분 |
| **Reviewer 2** *(핵심 5개 + 필수요건)* | ① **기존 서명 로그 대비 차별점(same-key full-history rewrite)** 미검증<br>② 로컬 Anvil은 독립 합의가 아님 → **독립 퍼블릭 체인 필요**<br>③ 8개 번들 구성·반복 수·분산 누락<br>④ 정직한 `scope_close`가 `FALSIFIED` 나온 이유 미설명<br>⑤ 해시/서명/컨트랙트 미명시, 형식 보안 논증 부재, 코드 요청 시 제공<br>**[결론 필수요건]** *독립 체인에서 동일 키 재작성 테스트 + 정직한 실행 `FALSIFIED` 판정 해명* |

---

## 2. 내 대응 전략 (어떻게 풀기로 생각했는가)

1. **핵심 테제 유지 & 원본 보존 우선:**
   - 내 논문의 본질(*"관측자료 제공자가 속일 때 Observability만으로는 막을 수 없다 → 3축 Verifiability"*)을 흔들지 않는다.
   - 초판(22쪽) 구조를 갈아엎지 않고 **원본 본문의 94.1%(530/563줄)를 유지**하면서 리뷰어가 찌른 결함만 수술식으로 보강한다(1차 초안 기준 Clean 27쪽 / Tracked 29쪽).
   - J-KICS용으로 섞여 있던 비대화 내용(Mac M4 Pro, 구 `gemini-3.1`, Firecrawl 단회 `393,600`, 불필요한 추가 그림 등)은 전부 배제하고 CMC 전용 실험·서술만 남긴다.
2. **변명 대신 실제 구현·실험으로 정면 돌파한 4대 기둥:**
   - **기둥 1 (버그 솔직 인정 + 정책 인지형 검증기 구현):** 구 프로토타입이 모든 정책에 `ExecutionOpen(n=1)`을 하드코딩해 `scope_close`를 오판했음을 투명하게 밝히고, `VerifierTrust.checkpoint_policy` 기반 정책별 검증기(`per_event`, `transition`, `scope_close`)를 구현해 재검증.
   - **기둥 2 (실제 Ethereum Sepolia + Same-Key Rewrite 비교):** OTel vs 외부 기준 없는 서명 로그(Signed Log) vs 제안 방식(Proposed)을 로컬 Anvil 3정책과 **실제 Ethereum Sepolia 테스트넷(`chain_id 11155111`)**에서 동일 키 전체 재작성·단일 수정으로 직접 비교.
   - **기둥 3 (오케스트레이터 모델 교체로 라이브 LLM + 체인 지연 4단계 분리):** 로컬 모델(`Qwen/Qwen3.5-9B`)과 상용 클라우드 2종(`gemini-4-helium`, `gpt-6.2-sol`)으로 Anvil $n=10$(90회) 및 실제 Sepolia(56 tx)를 돌려 `LLM 호출 / 오프체인 기록+검증 / 온체인 앵커링 / 전체 Wall`을 완전 분리 계측.
   - **기둥 4 (형식 명세 + 보안 명제 + 자동화 검증):** SHA-256, Ed25519(RFC 8032), JCS(RFC 8785), 13개 도메인 태그, `IntegrityRegistry.sol` ABI, `compute_trust_pin`($h_T$) 고정 절차, PPT 공격자 모델 + Propositions 1–3 증명 + 7개 적대적 유형 표 + 13개 보안 단위 테스트 + 14개 골든 벡터 테스트(37개 기준 벡터) + 48/48 오프라인 재현 아카이브 구축.
3. **못 하는 것은 정직하게 경계 설정 (과장 제거):**
   - `eliminates reliance` 전면 삭제 → `reduces reliance ... under A1--A4`.
   - 단일 여행 시나리오 한계는 인정하되, **상용 외부 서비스가 기밀성 때문에 내부 기록·서명 관측을 공개하지 않는 현실을 해결하기 위해 선택적 공개를 제안한 것이므로 모의 판매자/인박스 사용이 프로토타입 검증에 불가피함**을 학술적으로 방어.
   - 대기업형 중앙 PKI보다 **사용자 보유 기반 비수탁(non-custodial) 신뢰 최소화**로 초점을 정리.

---

## 3. 고안한 실험과 실제 나온 결과 요약

| 실험 블록 | 설계 의도 (대응 리뷰어) | 핵심 실측 결과 (모두 동결 JSON 검증 완료) |
|---|---|---|
| **① Legacy 8-Bundle 재검증** (`N-01..04`, `F_A-01..04`) | R1 Major 4, R2 지적 3·4 (`scope_close` 버그 해명 & 8번들 구성/분산) | 정책 일치 시 `per_event` **8/8 V** (`6,404,960` gas), `scope_close` **8/8 V** (`544,905` gas, **−91.5%**). 종료 기록만 주고 `per_event` 요구 시 **8/8 I** (`missing_checkpoint`). |
| **② 6-Actor 테스트베드 7 E2E + 13 보안 단위 테스트** | R1 Major 3·5, Minor 3 (후보 삽입 튜플, 7개 사례 검증, 스키마 노출) | 6-actor / 7-scope / 79-event(골든 테스트 **14/14**, 37개 벡터). Mock & Qwen 모두 **7/7 E2E** 일치(후보 삽입 `F/V/V`, `candidate_set_difference`). 보안 단위 테스트 **13/13** 통과. 예약 공개 `138 B` (`1/79 = 1.27%`), 검색 원문 `0 B` (+ HMAC 공개 투영 `2,874–2,941 B`). |
| **③ Same-Key Rewrite 비교** (`OTel` vs `Signed Log` vs `Proposed`) | **R2 핵심 필수요건**, R1 Major 2·3 | 동일 키 전체 재작성·단일 수정 시 **OTel=V, Signed Log=V**로 통과하나 **Proposed=F** (`checkpoint_equivocation` / 원 체크포인트 재검사 `prefix_root_mismatch`). Anvil 3정책 + Sepolia Mock + **Sepolia 라이브 `gpt-6.2-sol`**(블록 `12440875`, 추가 0 tx) 전부 동일 확인. |
| **④ Local Anvil 3모델 × 3정책 × $n=10$** (+ Mock $n=10$) | R1 Major 5·6 (반복 수·분산·라이브 LLM 경계 분리) | `Qwen/Qwen3.5-9B`, `gemini-4-helium`, `gpt-6.2-sol` 총 **90/90 V/V/V (재시도 0회)**. 가스 절감 `transition −32.5%`, `scope_close −91.1%`. 모델이 바뀌어도 **오프체인 `Rec+Ver`는 52–80 ms (IQR 2–6 ms)로 불변** (LLM 호출 1.2–2.5 s와 명확히 분리). |
| **⑤ Live Ethereum Sepolia (`11155111`) 총 202 tx** | **R2 핵심 필수요건**, R1 Major 6 | 컨트랙트 `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92` (2-block confirmations).<br>• **3정책 스케일링(146 tx):** `per_event 48.76M` / `transition 32.76M (−32.8%)` / `scope_close 4.31M (−91.2%)` gas (Anvil 대비 `3.48–3.50×`, `0.00005274 ETH`).<br>• **라이브 3모델(56 tx, 재시도 0회, `0.00002221 ETH`):** `gpt-6.2-sol` `scope_close` $n=5$ (`5/5 V/V/V`, `Rec+Ver 47.7 ms`, `Anchor 186.4 s`, `Wall 189.1 s`) + `ticket-substitution` (`F/V/V`, 7 tx) + `Qwen`(7 tx, `V/V/V`) + `gemini-4-helium`(7 tx, `V/V/V`). 잔액 1 wei 오차 없이 대사 완료. |

---

## 4. 지금 보내드리는 Tracked Version (Step 2 완료본) 안내

- **현재 상태:** Step 2 완료 — **Clean 28쪽 (오류·경고·Overfull 0건)** / **Tracked 30쪽 (`latexdiff --flatten` FM 방식, Abstract·Data Availability 변경 표시 포함, 중복 앵커 0건)**.
- **원본 보존율:** 초판 22쪽 대비 본문 **529/563줄(94.0%) 유지** (`cmc-final.tex` 98.3%, `front.tex` 87.3%, `architecture.tex` 98.1%, `evaluation.tex` 83.7%).
- **Step 2에서 반영된 확정 사항:**
  - **안 C 반영 (11쪽 §3.4 도입부):** `Cryptographic Primitives.` 2문단 신설 (확률적 LLM 내부 대신 결정론적 경계 관측 + 표준 암호 프리미티브 조합, 기존 `[21–25]`만 인용해 참고문헌 `1..51` 순서 불변).
  - **포렌식 감사 정밀 보정 5건:** 수신 RAW salt 현 SDK 일치(10쪽), 3고정 정책·`t_n` 비움·`scope_close` 발견 경로(13쪽), Eq. (8) 추가 opening 오류 `FALSIFIED`(16쪽), Table 9 마지막 행명 `Declared proof withheld (OTel retained)`(21쪽), §4.1 초판/공개 저장소 경계(18쪽) + §6 `(e.g., in Lean)`(25쪽).
  - **순수 CMC 공개 저장소 완료 (`/Users/nooyom/agent/verifiable-mas-public/`):** 구 J-KICS·내부 파일 51개 제거, `cli/main.py` 원서명 스냅샷 저장·`POLICY_GAS` 현실화·단위/Foundry 테스트 보강, `reproducibility/EXPERIMENT_LOGS.md`(Sepolia 직접 검증 커맨드 + 정제 로그 큐레이션) 추가, `138` 파일 SHA-256·`36/36` 오프라인 재현·`237` pytest·`7` Foundry·Anvil E2E 전수 통과.
- **참고문헌:** 기존 44편 + 신규 peer-reviewed/RFC 7편 = **51편**, 첫 인용 순 `1..51` 완전 순차 정렬.
- **Tracked PDF 핵심 변경 위치 내비게이션 (교수님 검토 가이드):**
  - **1쪽:** Abstract (과장 완화, 통제된 사례·라이브 모델 분리 계측·Sepolia 동일 키 검증 반영)
  - **2–5쪽 (§1–§2, Table 1):** 기존 기법 vs 통합 기여 구분, C1–C5 판정 기준 본문 정의, Agent Flight Recorder·zkAgent 추가(13행 Table 1)
  - **6–7쪽 (§3.1, Table 4):** 잔여 공격면 표 신설 (`tab:residual-attacks`), A3 정책·신뢰 핀 보강
  - **13–14쪽 (§3.4.4):** 암호·인코딩·13개 도메인 태그·`IntegrityRegistry.sol` ABI·키 등록/교체/폐기·`h_T` 고정 명세
  - **16–17쪽 (§3.6, Props. 1–3, Table 6):** PPT 공격자 모델, 형식 보안 명제 3개와 증명, 7개 적대적 유형 표(18개 코드, 13개 보안 테스트)
  - **18–23쪽 (§4, Tables 7–11, Fig. 4):** 8-bundle & 6-actor 설명, 후보 삽입 `F/V/V`, Same-Key 비교 표(Table 9), 스키마 노출 감사, `ExecutionOpen` 버그 해명 & 2패널 Fig. 4, Sepolia 비용 표(Table 10), 3모델 단계별 지연 표(Table 11)
  - **23–25쪽 (§5–§6, Data Availability):** 시뮬레이션 정당화·비수탁 중심 한계 서술, 결론·향후 연구 갱신, 재현 패키지 공개 문구

---

## 5. 교수님과 논의하고 싶은 사항 (결정 필요 6가지)

### 안건 ① [핵심 구조 고민] **Cryptographic Primitives / Preliminaries 문단(절) 분리 및 J-KICS 보강 반영 여부**
- **배경:** 원래 별도로 준비하던 J-KICS 논문을 접고 CMC 1편에 집중하기로 했기 때문에, **참고문헌·이론 배경·프리미티브 설명 등 살을 더 붙일 수 있는 여지가 많다.** 특히 현재 Tracked 초안에서는 원본 변경을 최소화하려다 보니 암호 프리미티브(SHA-256, Ed25519, salted commitment, RFC 9162 Merkle, Merkle-DAG, JCS) 설명이 §1과 §3.4.4에 압축되어 들어가 있다.
- **교수님께 여쭤볼 방향성 비교:**

| 선택지 | 내용 및 방향성 | 장점 | 트레이드오프 / 리스크 |
|---|---|---|---|
| **안 A (현재 Tracked 초안 유지)** | 원본 94.1% 보존, **27쪽 Clean / 29쪽 Tracked** 유지. 프리미티브는 §3.4.4에 압축 유지. | 리뷰어가 1차 투고본 대비 바뀐 부분만 빠르게 확인 가능. 새 구조에 대한 2차 추가 지적 리스크 최소화. 마감(1/4) 전 안정적. | 프리미티브/사전 지식(Preliminaries)이 독립 절로 빠져 있지 않아 이론 구조가 다소 압축적임. |
| **안 B (Primitives/Preliminaries 절 신설 + J-KICS 선별 보강)** | §2 말미 또는 §3.1 앞에 **Cryptographic Primitives / Preliminaries 절**을 별도 분리하고, J-KICS에서 학술적으로 가치 있는 참고문헌·배경 설명을 선별 보강 (예: 목표 28–30쪽). | R1 Major 1("기존 기법 vs 통합 기여 명확화"), Minor 1("직렬화·도메인 분리"), R2("암호 명세")에 대해 교과서적으로 정돈된 구조 제공. 논문 단독 완결성 상승. | Tracked diff가 커지고 페이지가 증가(~29–31쪽). 새로운 문단에 대해 2차 리뷰 질문이 생길 수 있고, 1/4 마감 전 재편집·재검증 일정 고려 필요. |
| **안 C (절충안)** | 구조는 유지하되 §3.4 도입부 또는 §3.1 직후에 **짧은 1~2문단짜리 Cryptographic Primitives 블록**만 독립 배치 (+ 핵심 참고문헌 1~2편 선별 보강, 28쪽 이내 유지). | 원본 골격과 diff 가독성을 유지하면서도 프리미티브 가독성·기여 분리 효과를 동시에 확보. | 대규모 보강보다는 절제된 보강 수준. |

### 안건 ② **Sepolia `per_event` / `transition` 추가 반복 여부**
- 현재 Sepolia는 **총 202 tx** 완료 (`per_event 79 tx / transition 53 tx / scope_close 7 tx / same_key 7 tx` Mock 각 $n=1$ = 146 tx + 라이브 3모델 `scope_close` 56 tx, 그중 `gpt-6.2-sol` $n=5$). 지갑 잔액(`0.099918 ETH`) 여유 충분.
- `per_event`/`transition`을 $n=3$으로 추가하려면 ~2.5시간 소요되나, 가스·콜데이터는 결정론적(Anvil $n=10$ 변동률 <0.003%)이고 Sepolia 블록 확정 분산은 이미 `gpt-6.2-sol` $n=5$ (`186.4 s`, IQR `24.3 s`) 및 202 tx로 확보됨.
- **질문:** 현행 **202 tx 유지**로 충분한지, 아니면 `per_event`/`transition`도 반복을 추가할지?

### 안건 ③ **다중 모델 반복 실험의 검색 입력(카탈로그) 조건**
- 기존 초판 기준 시나리오(Firecrawl + Google Flights `KRW 236,700`)는 그대로 유지했고, 3모델 Anvil $n=10$ 및 Sepolia 56 tx 반복 실험은 외부 웹사이트 변동 노이즈를 제거하기 위해 고정 `catalog` 입력을 사용함.
- **질문:** 두 조건을 구분해 보고하는 현 서술이 충분한지?

### 안건 ④ **시뮬레이션 방어 논리 & 비수탁(Non-custodial) 확장 논리 배치**
- 현재 §5에 *"상용 서비스는 기밀성 때문에 내부 기록을 공개하지 않으며, 우리의 선택적 공개 설계가 그 장벽을 낮추므로 프로토타입에서는 모의 판매자/인박스가 불가피하다"* + *"사용자 보유 비수탁(non-custodial) 신뢰 최소화 중심"*으로 반영함.
- 대규모 실환경(수많은 유저·에이전트·툴) 확장 방어 논리(Web3의 **세션 키(EIP-4337/ERC-7715) · 자동 키 발견(`did:web`/JWKS/ENS) · Relayer/Paymaster & L2 Rollup 배치** — Ed25519 서명키와 secp256k1 제출키가 이미 분리되어 비수탁 유지 가능)를 **리뷰어 답변서에만 넣을지, 논문 §5에도 1문장 추가할지?**

### 안건 ⑤ **Public Repo 공개 시점 & 8개 번들(legacy 8 bundles) 처리**
- 현재 `cmc-final.tex` 97행은 *"영구 URL은 최종 출판본 단계에서 확정"*으로 되어 있으나, 새 Public GitHub Repo에 코드·정제 실험 아카이브를 **1/4 리비전 제출 전에 바로 공개하고 URL을 논문에 박을지**, 아니면 **Supplementary ZIP / 채택 시 공개**로 갈지 결정 필요.
- **8개 번들(`N-01..04`, `F_A-01..04`) 처리:** 공개 repo에는 이미 정제 리포트(`legacy_8bundles_report.json`: 8건 다이제스트·판정·비용·분산) + 골든 테스트 `14/14`(37개 벡터) + 6-actor 전체 오프라인 재현 쌍이 들어 있음. 구 프로토타입 원시 JSON까지 무리하게 올리지 않고 **정제 리포트 공개 + README 투명 명시(옵션 A)**로 가는 것이 적절한지 확인.

### 안건 ⑥ **Tracked Version 표시 스타일 확인**
- 현재 초안은 LaTeX 표준 `latexdiff` 기본형(**빨간 취소선 + 파란 물결밑줄**)으로 생성됨.
- 교수님 보시기에 **밑줄 없는 파란 글씨 + 빨간 취소선** 스타일이 더 깔끔하다면 최종본 생성 시 10초 만에 전환 가능.

---

## 6. 미팅 후 Phase 2 실행 계획 (결정만 나면 즉시 일괄 반영)

1. 미팅 확정 사항 반영 (안건 ①~⑥ 결정 반영 + 필요 시 추가 실험·문단 보강).
2. CMC 전용 **Public GitHub Repo** 최종 패키징 (구 J-KICS 아카이브 제거, 최종 논문 표·그림 번호와 100% 일치하는 `README.md`, `briefs/` 등 내부 문서 제외, `reproduce_paper.sh --offline` & `verify_gate.sh` 전수 통과) → 본인 최종 컨펌 후 업로드 & URL 논문 기입.
3. 최종 Clean PDF / Tracked PDF 재생성 + 독립 블라인드 감사 → 저자 작성 영문 반박 서신과 함께 **2027-01-04 전 포털 제출**.
