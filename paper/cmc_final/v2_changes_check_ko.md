# CMC 수정본 검수표 · tracked ver_2

**저자 확인용** · 2026년 12월 31일 · [Clean PDF](cmc-final.pdf) · [Tracked PDF](cmc-final-tracked.pdf) · [3분 요약](quick_digest_for_me_ko.md)

**최종 수정 사항**　[표 9](cmc-final-tracked.pdf#page=22)의 동일 키 재작성 비교와 [표 11](cmc-final-tracked.pdf#page=25)의 정상·발권 바꿔치기 실험을 GPT·Qwen·Gemini에 같은 조건으로 적용했다. [그림 4](cmc-final-tracked.pdf#page=24)는 원래의 간결한 도표 형식으로 되돌렸다. [§6](cmc-final-tracked.pdf#page=27)에서는 소프트웨어만으로 사용자가 직접 신뢰를 최소화하는 연구를 배포 확장보다 먼저 다룬다.

**Sepolia 집계**　모의 146 + 실제 모델 126 = 통합 평가 **272 tx**. 예비 실험 14 tx를 포함한 완료분은 **286 tx**다. 중단된 실행의 게시 3건까지 더한 누적 게시 수는 **289건**이다. 컨트랙트 배포는 별도다.

## 1. 빌드와 품질 검수

| 산출물 | 쪽수 | 오류 | 경고 | Overfull | Underfull | 중복 인용 키·PDF 목적지 경고 |
|---|---:|---:|---:|---:|---:|---:|
| [cmc-final.pdf](cmc-final.pdf) | 28 | 0 | 0 | 0 | 0 | 0 |
| [cmc-final-tracked.pdf](cmc-final-tracked.pdf) | 31 | 0 | 0 | 0 | 0 | 0 |

- [x] **최종 빌드**　[빌드 검수 기록](file:///tmp/cmc-c1.S9FCrvi7/build-qa.log), 각 로그의 출력 쪽수, 각 AUX의 `LastPage`, PDF 실측값이 일치한다. 별도로 재컴파일하지 않았다.
- [x] **인용과 표**　두 판 모두 인용 명령 79개, 첫 인용 순서와 서지 번호 [1]–[51] 일치, 검수상 결함과 금지 표현 각 0건이다. 표 11의 Sepolia 수치 24칸(6행 × 4열), 레지스트리 주소, 블록 번호와 가스 중앙값도 대조했다.
- [x] **변경 표시**　`latexdiff --flatten` 결과에서 이동한 서지 항목 3건의 삭제 위치에 번호가 붙지 않도록 조정했다. [한국어 대조본](cmc-final-tracked_ko.md)도 양쪽 PDF의 최종 번호를 따른다.
- [x] **공개용 저장소**　`verifiable-mas-public`의 단일 커밋 `f4b0a0de` 기준으로 SHA-256 **186/186**, 오프라인 재생 **50/50**이다. 기존 테스트 기록에서 pytest **237건**, Foundry **7건**이 통과했다. 이 집계는 공개용 패키지 기준이다.
- [x] **ver_1 보관**　[기존 Clean 28쪽·Tracked 30쪽과 대조용 TeX](file:///Users/nooyom/Library/Application%20Support/orca/agy-sessions/34cfb73fcb27359d2b6dcd8444e2739c/brain/ccc90edf-a0ce-4c45-a81d-0a58c5ee000b/scratch/v1_backup/)가 `scratch/v1_backup/`에 있다.

### 초판 대비 줄 보존율

[초판 22쪽의 원본 소스](file:///Users/nooyom/agent/paper/cmc_r1_original/)와 최종 Clean 소스를 파일별로 비교했다. 공백 줄과 조판 명령도 센다. ‘순서 유지’는 같은 순서로 남은 동일한 줄 수다. ‘이동 포함’은 동일한 줄마다 양쪽 파일에서 나타난 횟수 중 작은 값을 합산한다.

| 파일 | 초판 | 최종 | 순서 유지 | 이동 포함 |
|---|---:|---:|---:|---:|
| `cmc-final.tex` | 121 | 126 | 119 | 119 |
| `sections/front.tex` | 79 | 92 | 69 | 69 |
| `sections/architecture.tex` | 259 | 371 | 250 | 250 |
| `sections/evaluation.tex` | 104 | 207 | 86 | 86 |
| `sections/references.tex` | 135 | 156 | 123 | 134 |
| **합계** | **698** | **952** | **647/698 (92.69%)** | **658/698 (94.27%)** |

참고문헌 파일을 제외한 기존 집계 방식으로는 524/563줄(93.07%)이다. 순서 유지와 이동 포함의 차이 11줄은 모두 `references.tex`에서 생긴다.

### 절과 문단의 시작 쪽

[Clean AUX](file:///Users/nooyom/agent/paper/cmc_final/cmc-final.aux)와 [Tracked AUX](file:///Users/nooyom/agent/paper/cmc_final/cmc-final-tracked.aux)의 목차 및 라벨을 대조했다. **숫자를 누르면 해당 PDF의 그 쪽이 열린다.** 표와 그림은 본문이 처음 언급한 쪽과 실제 위치가 다를 수 있다.

| 번호 | 원고의 제목 | Clean | Tracked |
|---|---|---:|---:|
| §1 | Introduction | [1](cmc-final.pdf#page=1) | [1](cmc-final-tracked.pdf#page=1) |
| §2 | Background and Related Work | [3](cmc-final.pdf#page=3) | [3](cmc-final-tracked.pdf#page=3) |
| §2.1 | Agent Tracing and Provenance | [3](cmc-final.pdf#page=3) | [3](cmc-final-tracked.pdf#page=3) |
| §2.2 | Tamper-Evident Logs and Blockchain Anchoring | [3](cmc-final.pdf#page=3) | [3](cmc-final-tracked.pdf#page=3) |
| §2.3 | Authenticated Execution and Data Provenance | [4](cmc-final.pdf#page=4) | [4](cmc-final-tracked.pdf#page=4) |
| §2.4 | Research Gap | [4](cmc-final.pdf#page=4) | [4](cmc-final-tracked.pdf#page=4) |
| §3 | Architecture | [5](cmc-final.pdf#page=5) | [6](cmc-final-tracked.pdf#page=6) |
| §3.1 | Threat Model and Objectives | [5](cmc-final.pdf#page=5) | [6](cmc-final-tracked.pdf#page=6) |
| §3.2 | System Overview | [7](cmc-final.pdf#page=7) | [7](cmc-final-tracked.pdf#page=7) |
| §3.3 | Event Hierarchy | [8](cmc-final.pdf#page=8) | [9](cmc-final-tracked.pdf#page=9) |
| §3.3.1 | Delegation and Exchange Links | [9](cmc-final.pdf#page=9) | [9](cmc-final-tracked.pdf#page=9) |
| §3.3.2 | Scope Closure and Merkle-DAG | [10](cmc-final.pdf#page=10) | [11](cmc-final-tracked.pdf#page=11) |
| §3.4 | Commitments and Checkpoints | [11](cmc-final.pdf#page=11) | [11](cmc-final-tracked.pdf#page=11) |
| §3.4 문단 | Cryptographic Primitives. | [11](cmc-final.pdf#page=11) | [12](cmc-final-tracked.pdf#page=12) |
| §3.4.1 | Payload Commitments | [11](cmc-final.pdf#page=11) | [12](cmc-final-tracked.pdf#page=12) |
| §3.4.2 | Off-Chain Merkle-DAG | [11](cmc-final.pdf#page=11) | [12](cmc-final-tracked.pdf#page=12) |
| §3.4.3 | On-Chain Checkpoints | [12](cmc-final.pdf#page=12) | [13](cmc-final-tracked.pdf#page=13) |
| §3.4.4 | Cryptographic Instantiation, Encoding, Registry, and Key Pinning | [14](cmc-final.pdf#page=14) | [14](cmc-final-tracked.pdf#page=14) |
| §3.5 | Verification | [14](cmc-final.pdf#page=14) | [15](cmc-final-tracked.pdf#page=15) |
| §3.5.1 | Claim Consistency | [14](cmc-final.pdf#page=14) | [15](cmc-final-tracked.pdf#page=15) |
| §3.5.2 | History Integrity | [15](cmc-final.pdf#page=15) | [16](cmc-final-tracked.pdf#page=16) |
| §3.5.3 | Response-Byte Binding | [16](cmc-final.pdf#page=16) | [16](cmc-final-tracked.pdf#page=16) |
| §3.6 | Formal Security Analysis | [17](cmc-final.pdf#page=17) | [17](cmc-final-tracked.pdf#page=17) |
| §4 | Experiments | [17](cmc-final.pdf#page=17) | [18](cmc-final-tracked.pdf#page=18) |
| §4.1 | Experimental Setup | [17](cmc-final.pdf#page=17) | [18](cmc-final-tracked.pdf#page=18) |
| §4.2 | Three-Axis Verification | [19](cmc-final.pdf#page=19) | [21](cmc-final-tracked.pdf#page=21) |
| §4.2.1 | Booking Substitution | [19](cmc-final.pdf#page=19) | [21](cmc-final-tracked.pdf#page=21) |
| §4.2.2 | Confirmation Delivery | [20](cmc-final.pdf#page=20) | [21](cmc-final-tracked.pdf#page=21) |
| §4.2.3 | Candidate Insertion | [20](cmc-final.pdf#page=20) | [21](cmc-final-tracked.pdf#page=21) |
| §4.2.4 | Comparison with OTel | [20](cmc-final.pdf#page=20) | [22](cmc-final-tracked.pdf#page=22) |
| §4.3 | Integrity and Selective Disclosure | [21](cmc-final.pdf#page=21) | [22](cmc-final-tracked.pdf#page=22) |
| §4.3.1 | Tampering and Omission | [21](cmc-final.pdf#page=21) | [22](cmc-final-tracked.pdf#page=22) |
| §4.3.2 | Selective Disclosure | [21](cmc-final.pdf#page=21) | [23](cmc-final-tracked.pdf#page=23) |
| §4.4 | Anchoring Cost and Latency | [22](cmc-final.pdf#page=22) | [23](cmc-final-tracked.pdf#page=23) |
| §4.4.1 | Checkpoint Policies | [22](cmc-final.pdf#page=22) | [23](cmc-final-tracked.pdf#page=23) |
| §4.4.2 | Replay and Live Latency | [23](cmc-final.pdf#page=23) | [25](cmc-final-tracked.pdf#page=25) |
| §5 | Discussion | [24](cmc-final.pdf#page=24) | [26](cmc-final-tracked.pdf#page=26) |
| §6 | Conclusion | [25](cmc-final.pdf#page=25) | [27](cmc-final-tracked.pdf#page=27) |
| §7 | References | [26](cmc-final.pdf#page=26) | [28](cmc-final-tracked.pdf#page=28) |

### 표·그림·명제·알고리즘·수식

| 번호 | 내용 | Clean | Tracked |
|---|---|---:|---:|
| 표 1 | C1–C5 기준별 비교 | [5](cmc-final.pdf#page=5) | [5](cmc-final-tracked.pdf#page=5) |
| 표 2 | 기호 | [6](cmc-final.pdf#page=6) | [6](cmc-final-tracked.pdf#page=6) |
| 표 3 | 검증 관계별 증거와 참조값 | [7](cmc-final.pdf#page=7) | [7](cmc-final-tracked.pdf#page=7) |
| 표 4 | 가정이 깨지거나 운영자가 키를 통제할 때 남는 위협 | [7](cmc-final.pdf#page=7) | [8](cmc-final-tracked.pdf#page=8) |
| 표 5 | 이벤트와 생명주기 구조 | [10](cmc-final.pdf#page=10) | [11](cmc-final-tracked.pdf#page=11) |
| 표 6 | 스냅샷 인증 후 이력 검사에 대한 적대적 사례 | [18](cmc-final.pdf#page=18) | [18](cmc-final-tracked.pdf#page=18) |
| 표 7 | 실험 시나리오와 조건 | [19](cmc-final.pdf#page=19) | [20](cmc-final-tracked.pdf#page=20) |
| 표 8 | 수신함 상태와 관측에 따른 전달 주장 판정 | [20](cmc-final.pdf#page=20) | [21](cmc-final-tracked.pdf#page=21) |
| 표 9 | 동일 키 재작성과 증거 보류에 대한 이력 검사 | [21](cmc-final.pdf#page=21) | [22](cmc-final-tracked.pdf#page=22) |
| 표 10 | 정책별 가스·호출 데이터·확인 시간 | [23](cmc-final.pdf#page=23) | [24](cmc-final-tracked.pdf#page=24) |
| 표 11 | 모델 호출·기록과 검증·앵커링·전체 지연 | [24](cmc-final.pdf#page=24) | [25](cmc-final-tracked.pdf#page=25) |
| 그림 1 | 시스템과 통제 영역 | [8](cmc-final.pdf#page=8) | [8](cmc-final-tracked.pdf#page=8) |
| 그림 2 | 기준 예약 프로토타입의 이벤트 계층 | [9](cmc-final.pdf#page=9) | [10](cmc-final-tracked.pdf#page=10) |
| 그림 3 | Merkle-DAG와 누적 체크포인트의 역할 | [13](cmc-final.pdf#page=13) | [13](cmc-final-tracked.pdf#page=13) |
| 그림 4 | 이벤트별 앵커링 대비 가스 사용량 | [22](cmc-final.pdf#page=22) | [24](cmc-final-tracked.pdf#page=24) |
| 명제 1 | 주장 일관성과 증거가 부족할 때의 채택 거부 | [17](cmc-final.pdf#page=17) | [17](cmc-final-tracked.pdf#page=17) |
| 명제 2 | 이력 비상충성과 선언된 스코프의 완전성 | [17](cmc-final.pdf#page=17) | [17](cmc-final-tracked.pdf#page=17) |
| 명제 3 | 응답 바이트 결합 | [17](cmc-final.pdf#page=17) | [18](cmc-final-tracked.pdf#page=18) |
| 알고리즘 1 | 3축 실행 검증 | [16](cmc-final.pdf#page=16) | [17](cmc-final-tracked.pdf#page=17) |
| 식 (1) | 페이로드 커밋 | [11](cmc-final.pdf#page=11) | [12](cmc-final-tracked.pdf#page=12) |
| 식 (2) | 이벤트 해시 | [12](cmc-final.pdf#page=12) | [12](cmc-final-tracked.pdf#page=12) |
| 식 (3) | 노드 해시 | [12](cmc-final.pdf#page=12) | [13](cmc-final-tracked.pdf#page=13) |
| 식 (4) | DAG 루트 | [12](cmc-final.pdf#page=12) | [13](cmc-final-tracked.pdf#page=13) |
| 식 (5) | 체크포인트 헤더 | [13](cmc-final.pdf#page=13) | [14](cmc-final-tracked.pdf#page=14) |
| 식 (6) | 주장 일관성 | [15](cmc-final.pdf#page=15) | [15](cmc-final-tracked.pdf#page=15) |
| 식 (7) | 이력 무결성 | [15](cmc-final.pdf#page=15) | [16](cmc-final-tracked.pdf#page=16) |
| 식 (8) | 응답 바이트 결합 | [16](cmc-final.pdf#page=16) | [16](cmc-final-tracked.pdf#page=16) |
| LastPage | 마지막 쪽 | [28](cmc-final.pdf#page=28) | [31](cmc-final-tracked.pdf#page=31) |

**명제 2의 위치**　위 표의 쪽수는 AUX 라벨 기준이다. Tracked의 `prop:history` 라벨은 [17쪽](cmc-final-tracked.pdf#page=17)에 있고, 실제 진술과 증명은 [18쪽](cmc-final-tracked.pdf#page=18)에 인쇄되었다. Clean에서는 진술과 증명이 모두 [17쪽](cmc-final.pdf#page=17)에 있다.

### 본문에서 바로 찾을 위치

| 내용 | Clean | Tracked |
|---|---:|---:|
| §1 네 번째 기여 | [3](cmc-final.pdf#page=3) | [3](cmc-final-tracked.pdf#page=3) |
| §3.4.4 키 관리 | [14](cmc-final.pdf#page=14) | [15](cmc-final-tracked.pdf#page=15) |
| §4.1 보관 자료와 통합 평가 건수 | [18](cmc-final.pdf#page=18) | [19](cmc-final-tracked.pdf#page=19) |
| §4.1 단일 사례·장비의 선정 근거 | [19](cmc-final.pdf#page=19) | [19](cmc-final-tracked.pdf#page=19) |
| §4.2.3 서명된 후보 집합과 HMAC 비교 | [20](cmc-final.pdf#page=20) | [22](cmc-final-tracked.pdf#page=22) |
| §4.3.1 세 모델의 스냅샷 블록 | [21](cmc-final.pdf#page=21) | [23](cmc-final-tracked.pdf#page=23) |
| §4.4.1 Anvil 가스의 측정 범위 | [22](cmc-final.pdf#page=22) | [24](cmc-final-tracked.pdf#page=24) |
| §4.4.1 Sepolia 레지스트리·비용·누적 게시 | [23](cmc-final.pdf#page=23) | [25](cmc-final-tracked.pdf#page=25) |
| §4.4.2 지연과 판정 요약 | [23](cmc-final.pdf#page=23) | [26](cmc-final-tracked.pdf#page=26) |
| §5 단일 워크스테이션의 한계 | [25](cmc-final.pdf#page=25) | [26](cmc-final-tracked.pdf#page=26) |
| §6 통합 거래 수와 향후 연구 | [25](cmc-final.pdf#page=25) | [27](cmc-final-tracked.pdf#page=27) |
| 감사의 글·연구비 지원 | [25](cmc-final.pdf#page=25) | [27](cmc-final-tracked.pdf#page=27) |
| 저자 기여 | [25–26](cmc-final.pdf#page=25) | [28](cmc-final-tracked.pdf#page=28) |
| 자료 공개문·윤리 승인·이해상충·약어 | [26](cmc-final.pdf#page=26) | [28](cmc-final-tracked.pdf#page=28) |

## 2. tracked ver_1 → 최종 ver_2

[front.tex](sections/front.tex) · [architecture.tex](sections/architecture.tex) · [evaluation.tex](sections/evaluation.tex)에서 최종 줄 번호를 확인했다. `scratch/v1_backup/`에는 `front.tex` 단독 파일이 없어 해당 두 구절은 ver_1의 `cmc-final-tracked.tex`와 Track B 직전 소스로 교차 확인했다. 아래 1–9는 첫 수정 사항이다. 그 뒤에 Track B의 문장·도표 수정과 Track A·C1의 실험 통합을 구분해 정리했다. 영문 인용은 조판 명령을 풀어 쓴 구절이다.

### 1. §3.1 · 결과를 확정하는 상대방의 정의

[Clean 5](cmc-final.pdf#page=5) · [Tracked 6](cmc-final-tracked.pdf#page=6) · `architecture.tex` 7행

> **ver_1의 기준 문장**　The user-side controller defines the task and retains independent verification references, while a third-party verifier evaluates submitted evidence during a dispute.
>
> **ver_2에서 바로 뒤에 추가**　An external service outside the operator's domain that finalizes a delegated outcome (e.g., a seller or inbox) acts as a counterpart.

**뜻**　제어기와 검증기를 소개한 문장 뒤에 정의를 추가했다. 위임한 작업의 결과를 확정하는 외부 서비스가 운영자의 통제 영역 밖에 있을 때 그 서비스를 상대방이라 부른다. 발급은 판매자, 전달은 수신함이 해당한다.

**이유**　R1 Major 2. 에이전트가 보고한 결과를 누구의 관측과 대조하는지 먼저 밝힌다. 상대방이 사실대로 관측하고 키를 지킨다는 조건은 A1에 남는다.

### 2. §3.1 · 표 4의 잔여 위협과 공모

[Clean 7](cmc-final.pdf#page=7) · [Tracked 8](cmc-final-tracked.pdf#page=8) · `architecture.tex` 76, 81–84행

| 위치 | ver_1 | ver_2 |
|---|---|---|
| 캡션 | `Residual attack surface under assumption failures or operator key control.` | `Residual threats under assumption failures or operator key control.` |
| 1행 | `Missed or false input (A1 or A2 fails)` | `Capture omission, pre-signing fabrication, or operator--counterpart collusion (A1 or A2 fails)` |
| 2행 | `Silent counterpart (A1 missing)` | `Counterpart withholding or unavailability (A1 missing)` |
| 3행 | `Operator holds actor keys` | `Operator key control` |
| 3행 설명 | `The operator can edit or drop an unanchored suffix.` | `The operator can truncate or rewrite an unanchored suffix.` |
| 4행 | `Key or readback substitution (A3 or A4 fails)` | `Key substitution or spoofed readback (A3 or A4 fails)` |

**뜻**　캡션을 ‘남는 위협’으로 바꾸고 위협 주체와 시점을 명시했다.

1. 기록 경로에서 관측이 빠지거나 서명 전에 조작될 수 있다. 운영자와 상대방이 공모해 거짓 결과를 서명하면 A1의 독립적인 관측 근거가 사라진다.
2. 상대방이 결정적인 관측을 내지 않거나 이용할 수 없으면 주장은 `INSUFFICIENT`다. 이력은 별도로 검사한다.
3. 운영자가 키를 통제하면 미등록 이력의 뒷부분을 잘라 내거나 다시 쓸 수 있다. 등록된 부분과의 충돌은 독립적으로 고정한 기준으로 탐지한다.
4. 키 대체와 체인 조회 결과 위조를 구분한다. 최초 조회가 거짓이거나 고정값 자체가 바뀌면 별도의 교차 확인이 필요하다.

**이유**　R1 Major 2·3. ‘상대방이 응답하지 않음’과 ‘공모한 상대방이 거짓 관측에 서명함’은 다른 상황이다. 후자에서 자동으로 거짓 판정이 나온다고 주장할 수 없다.

### 3. §3.3 · 그림 2의 기준 사례와 순번

[Clean 9](cmc-final.pdf#page=9) · [Tracked 10](cmc-final-tracked.pdf#page=10) · `architecture.tex` 119행

> **ver_1**　illustrated using a flight-booking delegation workflow as an example.
>
> **ver_2**　illustrated using the baseline flight-booking prototype (Section 4.1) as an example.
>
> **ver_1**　within the booking-agent scope, sequence numbers order #15 and #16
>
> **ver_2**　within an illustrative 21-event booking-agent scope, contiguous sequence numbers (#1–#21) order #15 and #16

**뜻**　§4.1의 기준 항공권 예약 프로토타입을 예로 들었다. 그림의 예약 스코프에는 이벤트가 21개 있다. 연속 순번 #1–#21로 #15가 #16보다 앞섰음을 알 수 있고, #21은 #1–#20을 선행 이벤트로 직접 참조한다.

**이유**　순서와 DAG 의존 관계를 구분한다. 그림의 예시 21개를 6개 행위자 카탈로그 실험의 예약 스코프 22개와 혼동하지 않도록 기준 사례를 지정했다.

### 4. §3.4 · Cryptographic Primitives.

[Clean 11](cmc-final.pdf#page=11) · [Tracked 12](cmc-final-tracked.pdf#page=12) · `architecture.tex` 161행

> **ver_1**　We instantiate the collision-resistant hash ℋ with SHA-256 and use explicit domain-separation tags. We require salted hash commitments [21] to bind length-framed payload bytes and to hide them computationally while the random salt remains secret. Digital signatures Sig (Ed25519, RFC 8032 [25]) must be existentially unforgeable under chosen-message attacks (EUF-CMA). The deterministic canonical encoding Enc matches RFC 8785 JCS on the subset with ASCII keys and safe integers. Over these encoded records, Merkle-DAGs [22,23] bind explicit dependencies and RFC 9162 binary Merkle prefix trees [24] bind ordered event prefixes.
>
> **ver_2**　At the primitive layer, the protocol requires only standard security properties rather than a fixed algorithm suite: a collision-resistant hash function ℋ with explicit domain separation, a binding and computationally hiding salted hash commitment [21] over length-framed payload bytes, an existentially unforgeable (EUF-CMA) digital signature scheme Sig, and a deterministic canonical byte encoding Enc. Over these primitives, Merkle-DAGs [22,23] and RFC 9162 binary Merkle prefix trees [24] serve as authenticated data structures for explicit dependencies and ordered prefixes, respectively; Section 3.4.4 specifies the concrete prototype instantiation.

**뜻**　이 단락은 도메인을 분리한 충돌 저항성 해시, 길이를 붙인 바이트에 대한 솔트 커밋의 구속성·계산적 은닉성, EUF-CMA 서명, 결정적 정준 인코딩을 요구한다. 이 요소로 구성한 인증 자료구조 중 Merkle-DAG는 명시적 의존 관계를, RFC 9162 트리는 순서가 정해진 접두 구간을 담당한다.

**이유**　R1 Major 1·Minor 1, R2 지적 5. 필요한 성질과 구현 선택을 분리했다. SHA-256·Ed25519와 RFC 8785 JCS 호환 범위는 §3.4.4([Clean 14](cmc-final.pdf#page=14) · [Tracked 14–15](cmc-final-tracked.pdf#page=14))에서 확인한다.

### 5. §3.4.1 · 식 (1) 아래 길이 인코딩

[Clean 11](cmc-final.pdf#page=11) · [Tracked 12](cmc-final-tracked.pdf#page=12) · `architecture.tex` 169행

> **ver_1**　`where $\mathrm{frame}(m_e)$ prefixes the payload with its encoded byte length.`
>
> **ver_2**　`where $\mathrm{frame}(m_e) = \mathrm{uint64}_{\mathrm{BE}}(|m_e|) \,\|\, m_e$ prefixes the payload with its encoded byte length.`

**뜻**　페이로드의 바이트 길이를 64비트 부호 없는 정수로 빅엔디언 인코딩한 뒤 원래 바이트를 붙인다.

**이유**　R1 Minor 1. 식 (1)에 이미 풀어 쓴 바이트열과 본문의 `frame` 표기를 연결했다. 이 판에서 식 자체의 입력은 바뀌지 않았다.

### 6. §3.5.3 · 알고리즘 1의 3행

[Clean 16](cmc-final.pdf#page=16) · [Tracked 17](cmc-final-tracked.pdf#page=17) · `architecture.tex` 300행

> **ver_1**　`\State $\mathcal{S}_{\mathrm{req}} \gets \Call{DiscoverScopes}{S, s_0, \mathrm{PK}}$`
>
> **ver_2**　`\State $\mathcal{S}_{\mathrm{req}} \gets \Call{DiscoverScopes}{S, P_{\mathrm{pub}}, s_0, K_s, \mathrm{PK}}$`

**뜻**　`DiscoverScopes(S, s_0, PK)` → `DiscoverScopes(S, P_pub, s_0, K_s, PK)`. 공개 증거 패키지와 체크포인트 경계를 인자로 넘긴다.

**이유**　R1 Major 4, R2 지적 4. `per_event`와 `transition`에서는 원장에서 자식 선언을 찾는다. `scope_close`에서는 최종 루트가 인증한 공개 패키지에서 찾는다. 의사코드를 이 정책별 규칙에 맞췄다.

### 7. §4.1 · 원자료의 범위, 여행 사례, 단일 장비

[Clean 18](cmc-final.pdf#page=18) · [Tracked 19](cmc-final-tracked.pdf#page=19) · `evaluation.tex` 11행

> **ver_1**　four-format comparison and logs for 0.035% disclosure and 14.4 ms unrecorded replay latency
>
> **ver_2**　four-format comparison and measurements for 0.035% disclosure and 14.4 ms unrecorded replay latency

**ver_2에서 독립 문단으로 추가한 두 문장**　[Clean 19](cmc-final.pdf#page=19) · [Tracked 19](cmc-final-tracked.pdf#page=19) · `evaluation.tex` 13행

> Although focused on one travel-delegation workflow, this scenario exercises four structural boundary patterns common to high-stakes delegated MAS—multi-scope fan-out and aggregation (S_T vs. S_R), user approval binding, external side-effecting issuance with counterpart receipts, and state-closed delivery proof across contrasting payload sizes—while evaluating all seven adversarial failure classes in Table 6.
>
> Running the six actors as isolated loopback-TCP processes with distinct Ed25519 keys on one RTX 5090 workstation models logical trust boundaries without external network jitter to isolate off-chain evidence overhead (43–80 ms), whereas live cloud API selectors (gemini-4-helium, gpt-6.2-sol) and public Ethereum Sepolia separately measure inference and consensus confirmation latency.

**뜻과 이유**　R1 Major 5·6, Minor 4 및 R2 지적 2·3에 대한 실험 범위를 분명히 했다.

- **보관 자료**　`logs`를 `measurements`로 바꿨다. 초기 연구의 공개 비율 0.035%와 기록 기능을 끈 재생 지연 14.4 ms는 보고된 측정값이다. 현 공개 패키지에는 초기 재생 시간의 원시 로그가 없다.
- **한 가지 여행 업무**　여러 스코프의 분기와 취합(`S_T`와 `S_R`), 승인 결합, 상대방 영수증을 수반하는 발급, 상태를 마감한 뒤의 전달 증명을 크기가 다른 페이로드에서 다뤘다. 표 6의 적대적 유형 7개와 종단 간 시나리오 7개는 별도로 집계한다.
- **한 대의 RTX 5090**　Anvil의 실제 모델 실험에서는 행위자 6개가 서로 다른 Ed25519 키를 사용하고 별도 프로세스에서 루프백 TCP로 통신했다. 클라우드 API 호출과 공개 Sepolia의 앵커링 지연은 따로 쟀다. [실험 기록](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/EXPERIMENT_LOGS.md)에 따르면 Anvil 모의 실험과 Sepolia의 통합 실제 모델 실험 18회는 ASGI로 수행했다. 표 11의 기록·검증 약 43–80 ms는 모의 실험까지 포함한 행별 값의 범위다.

### 8. §5 · 단일 워크스테이션의 한계

[Clean 25](cmc-final.pdf#page=25) · [Tracked 26](cmc-final-tracked.pdf#page=26) · `evaluation.tex` 201행

> **ver_1의 기준 문장**　Our evaluation covers a single travel-delegation scenario with simulated seller and inbox endpoints and a single Sepolia wallet.
>
> **ver_2에서 바로 뒤에 추가**　This single-workstation emulation does not capture geographically distributed multi-organization contention or large-scale concurrent agent swarms.

**뜻**　기존의 단일 여행 시나리오·모의 판매자와 수신함·Sepolia 지갑 하나라는 조건 뒤에 한 문장을 더했다. 여러 지역에 분산된 기관 간의 자원 경합과 대규모 에이전트 군집의 동시 실행은 재현하지 못했다.

**이유**　R1 Minor 4. §4.1에서 설명한 논리적 격리가 실제 다기관 분산 환경까지 입증하는 것으로 읽히지 않게 했다.

### 9. §6 · EVM 연동을 배포 단계의 후속 과제로 명시

[Clean 25](cmc-final.pdf#page=25) · [Tracked 27](cmc-final-tracked.pdf#page=27) · `evaluation.tex` 207행

> **ver_1**　Future work includes user-controlled, non-custodial key lifecycle management, cross-domain admission plugins and batched or layer-2 anchoring.
>
> **최종 ver_2의 배포 확장 문장**　On the deployment side, remaining extensions include independently administered multi-organization endpoints with live withholding recovery, user-controlled non-custodial key lifecycle management and batched or layer-2 rollup anchoring (e.g., via ERC-4337 account abstraction with scoped session keys, paymasters, and batched operations), cross-domain admission plugins, and composition with orthogonal HTTP payment boundaries (e.g., x402) where signed payment and service receipts serve as counterpart observations.

**뜻과 이유**　비수탁 키 관리와 일괄·L2 롤업 앵커링의 예로 ERC-4337 계정 추상화, 범위를 제한한 세션 키, 페이마스터, 작업 일괄 처리를 들었다. x402 같은 별도 HTTP 결제 경계에서는 서명된 결제·서비스 영수증을 상대방 관측으로 사용할 수 있다. 다기관 환경의 증거 보류 후 복구와 도메인 간 관측 채택 플러그인도 배포 과제다. 현재 프로토타입에서 이 기능을 구현하거나 평가했다는 주장은 없다.

### Track B · 문장과 구성 8건

| 번호 | 최종 소스 | ver_1 → 최종 ver_2 | Clean | Tracked |
|---|---|---|---:|---:|
| B1 | `front.tex` 15행 · 기여 4 | 동일 키 재작성 시험의 소개를 `on Anvil and Ethereum Sepolia`에서 `on Ethereum Sepolia`로 좁혔다. 초록과 표 9에는 두 환경의 결과를 유지했다. | [3](cmc-final.pdf#page=3) | [3](cmc-final-tracked.pdf#page=3) |
| B2 | `front.tex` 69행 · 표 1 | Agent Flight Recorder의 `Event inclusion proofs`를 `Merkle inclusion proofs`로 구체화했다. 에포크 루트와 C1–C5 등급은 그대로다. | [5](cmc-final.pdf#page=5) | [5](cmc-final-tracked.pdf#page=5) |
| B3 | `architecture.tex` 215행 · §3.4.4 | `We use`로 시작한 구현 설명을 `Our prototype instantiates the abstract primitives`로 바꿨다. SHA-256·Ed25519·32 B CSPRNG 솔트를 사용하되 §3.4의 조건을 만족하는 해시와 서명으로 교체해도 검증 규칙은 유지된다. | [14](cmc-final.pdf#page=14) | [14](cmc-final-tracked.pdf#page=14) |
| B4 | `architecture.tex` 232행 · §3.4.4 | 기존 외부 PKI·HSM·CRL·OCSP 예시에 비수탁형 EVM 스마트 계정의 ERC-4337 세션 키와 키 교체를 더했다. 키 관리는 검증 모듈 외부에서 맡는다. 프로토타입은 실행별로 키를 고정하고 실시간 폐기 조회를 하지 않는다. | [14](cmc-final.pdf#page=14) | [15](cmc-final-tracked.pdf#page=15) |
| B5 | `evaluation.tex` 11·13행 · §4.1 | 보관 자료와 테스트베드 설명을 마친 뒤 `Although focused`로 시작하는 문단을 분리했다. 사례와 단일 장비의 선정 근거를 이 문단에 모았다. | [18–19](cmc-final.pdf#page=18) | [19](cmc-final-tracked.pdf#page=19) |
| B6 | `evaluation.tex` 72행 · §4.2.3 | 실행별 HMAC-SHA256 가명을 담은 서명된 `tool_response`(`S_T`)와 `peer_response`(`S_R`)를 인증한다. `S_R ∖ S_T`로 삽입한 식별자 한 개를 찾는 절차를 명시했다. | [20](cmc-final.pdf#page=20) | [22](cmc-final-tracked.pdf#page=22) |
| B7 | `evaluation.tex` 144행 · §4.4.1 | Anvil 가스에 `prototype-specific`을 붙여 `IntegrityRegistry.sol`에 따른 값이며 컨트랙트 배포 비용을 제외했다고 밝혔다. | [22](cmc-final.pdf#page=22) | [24](cmc-final-tracked.pdf#page=24) |
| B8 | `evaluation.tex` 148–149행 · §4.4.2 | `Replay Latency` → `Replay and Live Latency`. 결정적 세션 재생에 `excluding live LLM inference and public-chain confirmation`을 추가했다. 초기 재생의 원시 로그는 확보하지 못했다. | [23](cmc-final.pdf#page=23) | [25](cmc-final-tracked.pdf#page=25) |

**표 7**　[Clean 19](cmc-final.pdf#page=19) · [Tracked 20](cmc-final-tracked.pdf#page=20) · `evaluation.tex` 23행에서 `\renewcommand{\arraystretch}{1.15}`로 행 간격을 조정했다.

**그림 4**　[Clean 22](cmc-final.pdf#page=22) · [Tracked 24](cmc-final-tracked.pdf#page=24) · [최종 원도](figures/october-booking-cost.pdf)를 원래의 간결한 짙은 슬레이트색(dark slate) 막대 도표로 복원했다. 캡션과 수치는 유지했다. (a)는 기존 Anvil 번들 8건의 호출 데이터·가스 중앙값과 이력 판정이다. (b)는 6개 행위자의 정책별 가스와 3축 판정이다. 이벤트별 대비 전이·종결의 절감률은 Anvil 32.5%·91.1%, Sepolia 32.8%·91.2%다.

### Track A + C1 · 세 모델에 동일하게 적용한 Sepolia 평가

**변경 범위**　ver_1에서는 GPT만 정상 5회, 발권 바꿔치기 1회와 동일 키 재작성 비교를 수행했다. Qwen·Gemini의 12월 30일 단발성 실행은 각각 예비 실험으로 분리했다. 두 모델도 GPT와 같은 조건으로 실행하여 통합 표본을 완성했다. 예비 실험 2회는 중앙값과 IQR에서 제외했다.

| 모델 | 정상 5회 | 발권 바꿔치기 1회 | 동일 키 재작성 | 첫 정상 스냅샷 블록 | 통합 tx |
|---|---|---|---|---:|---:|
| `gpt-6.2-sol` | 5/5 V/V/V | F/V/V | V/V/F | `12440875` | 42 |
| `Qwen/Qwen3.5-9B` | 5/5 V/V/V | F/V/V | V/V/F | `12446941` | 42 |
| `gemini-4-helium` | 5/5 V/V/V | F/V/V | V/V/F | `12447031` | 42 |
| **합계** | **15/15** | **3/3** | **3/3** | **추가 0 tx** | **126** |

- **정상과 발권 바꿔치기**　주장 / 이력 / 응답 바이트 순서다. 발권 바꿔치기는 `ticket_mismatch`로 주장만 F였다. `scope_close`에서 모델별 정상 35 tx와 바꿔치기 7 tx를 사용했다. 총 18회 모두 ASGI로 실행했고 재시도는 0회였다. 정상 **15/15 V/V/V**, 발권 바꿔치기 **3/3 F/V/V**다.
- **표 9의 동일 키 재작성**　OTel / 비앵커 서명 로그 / 제안법의 이력 검사 순서다. 각 모델의 첫 정상 스냅샷을 재사용했다. **3/3 V/V/F**로, 제안법은 세 건 모두 `checkpoint_equivocation`으로 이력을 F로 판정했다. 별도 전체 재생을 주장 / 이력 / 응답 바이트 순으로 읽으면 F/F/I다.

#### 거래 수와 지갑 대조

| 집계 | 계산 | 결과 |
|---|---|---:|
| 모의 실행 | 이벤트별 79 + 전이 53 + 종결 7 + 재작성 비교용 7 | 146 tx |
| 실제 모델 통합 표본 | (정상 5회 + 바꿔치기 1회) × 7 tx × 3종 | 126 tx |
| 논문의 통합 평가 | 모의 146 + 실제 모델 126 | **272 tx** |
| 완료된 전체 평가 | 통합 272 + 예비 2회 × 7 tx | **286 tx** |
| 레지스트리 누적 게시 | 완료 286 + 중단된 실행에서 게시한 3건 | **289건** |

**대조 기준**　Sepolia 체인 `11155111`, 확인 2회. 블록 `12390415`에서 배포한 `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92`를 재사용했다. 모의 146건은 블록 `12390433–12390732`에서 0.00005274 ETH, 실제 모델 통합 126건은 `12440863–12447103`에서 0.00007586 ETH를 썼다. 블록 `12447104`에서 `publicationCount() = 289`, 남은 잔액 0.099856975639 ETH(반올림), 지갑 대조 차이 **0 wei**다. 마지막 평가 거래 블록과 대조 블록은 한 블록 차이다.

#### 표 11 · Sepolia 6행

정상은 모델별 `n=5`의 중앙값(IQR), 바꿔치기는 모델별 `n=1`이다. 기존 4행에서 Qwen과 Gemini의 정상 단발 값을 교체하고 각 모델의 바꿔치기 행을 추가했다.

| 모델 | 구분 | LLM (ms) | Rec+Ver (ms) | Anchor (s) | Wall (s) |
|---|---|---:|---:|---:|---:|
| GPT | 정상 | 1,550.7 (145.2) | 47.7 (2.8) | 186.4 (24.3) | 189.1 (24.3) |
| GPT | 항공권 바꿔치기 | 2,355.9 | 47.9 | 198.5 | 201.9 |
| Qwen | 정상 | 2,439.4 (71.9) | 48.1 (3.0) | 214.8 (30.2) | 218.6 (30.3) |
| Qwen | 항공권 바꿔치기 | 2,434.9 | 46.6 | 210.4 | 213.9 |
| Gemini | 정상 | 1,680.8 (336.5) | 47.8 (5.1) | 177.3 (11.8) | 180.6 (12.3) |
| Gemini | 항공권 바꿔치기 | 2,262.3 | 44.7 | 190.0 | 193.3 |

표 11의 모든 행에서 기록·검증 시간은 약 43–80 ms(모의 포함), 실제 모델 호출은 1.2–2.5 s다. Sepolia의 실제 모델 실행에서는 7 tx 앵커링(Anchor)에 177–215 s가 걸렸고, 전체 시간(Wall)은 181–219 s였다. 표 10의 확인 대기 시간에 수수료 지불자의 잠금 대기와 로그 확인 등을 더한 값이 표 11의 Anchor다.

#### 본문과 표에 반영한 위치

| 최종 `evaluation.tex` | 변경 | Clean | Tracked |
|---|---|---:|---:|
| 11행 · §4.1 | 통합 272 tx와 단발성 예비 실험 2회의 14 tx를 따로 기재했다. | [18](cmc-final.pdf#page=18) | [19](cmc-final-tracked.pdf#page=19) |
| 86행 · 표 9 | 캡션의 `mock and live GPT`를 `mock and all three live models`로 바꿨다. Anvil은 정책 세 가지, Sepolia는 종결 정책이다. | [21](cmc-final.pdf#page=21) | [22](cmc-final-tracked.pdf#page=22) |
| 101행 · §4.3.1 | GPT만 제시하던 스냅샷을 세 모델로 늘렸다. 각각 추가 0 tx와 V/V/F의 사유를 명시했다. | [21](cmc-final.pdf#page=21) | [23](cmc-final-tracked.pdf#page=23) |
| 146행 · §4.4.1 | 거래 수, 비용, 대조 블록, 지갑 차이와 모델별 정상 가스를 갱신했다. 가스 중앙값(IQR)은 GPT 4,306,435(12), Qwen 4,306,411(12), Gemini 4,306,423(36)이다. 바꿔치기는 모두 4,306,435 가스다. | [23](cmc-final.pdf#page=23) | [25](cmc-final-tracked.pdf#page=25) |
| 178–184행 · 표 11 | 정상 5회·바꿔치기 1회로 통일한 6행에 시간과 단위를 반영했다. | [24](cmc-final.pdf#page=24) | [25](cmc-final-tracked.pdf#page=25) |
| 189행 · §4.4.2 | Anvil 실제 모델 90/90과 Sepolia 정상 15/15, 발권 바꿔치기 3/3, 재시도 0회와 지연 범위를 반영했다. | [23](cmc-final.pdf#page=23) | [26](cmc-final-tracked.pdf#page=26) |
| 205·207행 · §6 | 통합 272 tx와 예비 14 tx를 분리하고 향후 연구의 첫 문장을 복원했다. | [25](cmc-final.pdf#page=25) | [27](cmc-final-tracked.pdf#page=27) |

**§6의 첫 연구 과제**　`Future work will pursue software-only, user-accessible trust minimization that avoids dedicated hardware trust`로 시작한다. 기록 시점의 입력을 인증하는 하드웨어 독립적 zkTLS와 프라이버시를 보호하는 선택적 공개용 zkVM 증명을 결합할 때 실제 증명 생성 비용을 고려한다. 세 판정 규칙의 기계화된 형식 검증(예를 들어 Lean)도 포함한다. 두 번째 문장에서 위 9번의 배포 확장을 다룬다.

**조판**　C1에서 §4의 표·그림 주변 간격을 조정하고 표 11에 `\arraystretch` 0.96을 적용했다. §5의 두 문단은 줄바꿈만 조정했다. Track B와 비교해 AUX의 절·표·그림·식·명제·알고리즘 쪽수는 바뀌지 않았다.

## 3. 초판 → tracked ver_2 심사 대응 확인

[기존 변경 원장](revision_changelog_ko.md)의 19건은 **편집자 1 + R1 총평 1 + R1 Major 6 + R1 Minor 4 + R2 7**이다. 편집자와 R1 총평을 먼저 확인한다. 아래 표는 R1의 세부 쟁점 10행과 R2의 9행으로 구성했다. R2 지적 3과 5를 각각 3a·3b, 5a·5b로 나눈 것은 저자 점검용 구분이다.

- [x] **편집자**　첫 인용 [1]–[51]과 서지 순서가 일치한다. 참고문헌은 [Clean 26–28](cmc-final.pdf#page=26) · [Tracked 28–31](cmc-final-tracked.pdf#page=28)이다.
- [x] **R1 총평**　초록([Clean 1](cmc-final.pdf#page=1) · [Tracked 1](cmc-final-tracked.pdf#page=1))과 논의·결론([Clean 24–25](cmc-final.pdf#page=24) · [Tracked 26–27](cmc-final-tracked.pdf#page=26))에서 A1–A4에 따른 사후 이력 보존과 실제로 평가한 범위를 구분했다.

☑는 해당 원고 위치와 반영 내용을 대조했다는 뜻이다. V = `VERIFIED`, F = `FALSIFIED`, I = `INSUFFICIENT`. 통상 세 자리는 **주장 / 이력 / 응답 바이트** 순서다. **표 9만** 세 방법의 이력 검사를 나란히 놓았다.

### R1 · 주요 의견 6건

| 확인 | 원장 항목 | 지적 | 위치 | Clean | Tracked | 반영한 내용과 한계 |
|---|---|---|---|---|---|---|
| ☑ | Major 1 | 통합 기여와 비교 등급 | §1, §2.4, 표 1 | [2–3](cmc-final.pdf#page=2), [4](cmc-final.pdf#page=4), [5](cmc-final.pdf#page=5) | [2–3](cmc-final-tracked.pdf#page=2), [4](cmc-final-tracked.pdf#page=4), [5](cmc-final-tracked.pdf#page=5) | 스코프 종결·교환·체크포인트·3축 판정의 통합을 기여로 제시했다. Agent Flight Recorder는 머클 포함 증명을 제공한다. 제안법의 C5는 A1에 의존해 △다. |
| ☑ | Major 2 | 누락·공모·키 통제 | §3.1, 표 3·4·8 | [5](cmc-final.pdf#page=5), [7](cmc-final.pdf#page=7), [20](cmc-final.pdf#page=20) | [6](cmc-final-tracked.pdf#page=6), [7](cmc-final-tracked.pdf#page=7), [8](cmc-final-tracked.pdf#page=8), [21](cmc-final-tracked.pdf#page=21) | 서명 전 조작, 상대방과의 공모, 미등록 구간이 남는다. 결정적 관측이 없으면 주장 I와 이력 V가 공존할 수 있다. |
| ☑ | Major 3 | 공격자 권한·사전 인증·보장 | §3.4.4, 알고리즘 1, §3.6, 표 6 | [14](cmc-final.pdf#page=14), [16](cmc-final.pdf#page=16), [17](cmc-final.pdf#page=17), [18](cmc-final.pdf#page=18) | [14–15](cmc-final-tracked.pdf#page=14), [17](cmc-final-tracked.pdf#page=17), [18](cmc-final-tracked.pdf#page=18) | 호출자가 `verify_trust_pin`으로 키·정책 등 신뢰 입력을 확인하고 주장 문맥을 별도 인증한다. 검증기는 스냅샷을 대조한다. 명제 3개와 적대적 유형 7개를 제시했다. |
| ☑ | Major 4 | 정상 종결의 F 오판 | 식 (7), 알고리즘 1, §4.4.1, 그림 4 | [15](cmc-final.pdf#page=15), [16](cmc-final.pdf#page=16), [22](cmc-final.pdf#page=22) | [16](cmc-final-tracked.pdf#page=16), [17](cmc-final-tracked.pdf#page=17), [23–24](cmc-final-tracked.pdf#page=23), [24](cmc-final-tracked.pdf#page=24) | 모든 정책에 첫 체크포인트를 강제하던 오류를 고쳤다. 정책에 맞는 정상 이력은 V, 필수 증거만 없으면 I, 확인된 충돌은 F다. |
| ☑ | Major 5 | 반복·분산·후보 삽입·재현 | §4.1, 표 7, §4.2.3, 표 10·11, 자료 공개문 | [17–19](cmc-final.pdf#page=17), [19](cmc-final.pdf#page=19), [20](cmc-final.pdf#page=20), [23](cmc-final.pdf#page=23), [24](cmc-final.pdf#page=24), [26](cmc-final.pdf#page=26) | [18–19](cmc-final-tracked.pdf#page=18), [20](cmc-final-tracked.pdf#page=20), [21–22](cmc-final-tracked.pdf#page=21), [24](cmc-final-tracked.pdf#page=24), [25](cmc-final-tracked.pdf#page=25), [28](cmc-final-tracked.pdf#page=28) | 서명된 가명 집합의 `S_R ∖ S_T`에 추가 후보 한 건이 남아 F/V/V였다. 번들 구성, 반복 단위, IQR과 재생 절차를 명시했다. |
| ☑ | Major 6 | 재생·가스의 해석 범위 | 그림 4, 표 10·11, §4.4.2와 결과 문단 | [22](cmc-final.pdf#page=22), [23](cmc-final.pdf#page=23), [24](cmc-final.pdf#page=24) | [24](cmc-final-tracked.pdf#page=24), [25](cmc-final-tracked.pdf#page=25), [26](cmc-final-tracked.pdf#page=26) | 초기 재생에는 실제 추론과 공개 체인 확인이 빠지며 원시 로그는 없다. 신규 측정은 모델·증거·앵커링·전체 시간을 구분했다. Anvil 가스는 프로토타입에 한정되며 배포를 제외했다. |

### R1 · 세부 의견 4건

| 확인 | 원장 항목 | 지적 | 위치 | Clean | Tracked | 반영한 내용과 한계 |
|---|---|---|---|---|---|---|
| ☑ | Minor 1 | 직렬화·도메인 분리 | §3.4, 식 (1)–(5), §3.4.4 | [11–14](cmc-final.pdf#page=11), [14](cmc-final.pdf#page=14) | [11–14](cmc-final-tracked.pdf#page=11), [14–15](cmc-final-tracked.pdf#page=14) | 원시 HTTP 본문과 정준 JSON, 32 B 솔트, 길이·도메인 태그를 명시했다. JCS 호환 범위는 ASCII 키와 안전한 정수까지다. |
| ☑ | Minor 2 | 키 등록·교체·폐기 | 표 5, §3.4.4, 표 6 | [10](cmc-final.pdf#page=10), [14](cmc-final.pdf#page=14), [18](cmc-final.pdf#page=18) | [11](cmc-final-tracked.pdf#page=11), [14–15](cmc-final-tracked.pdf#page=14), [18](cmc-final-tracked.pdf#page=18) | 실행 전 키를 고정하고 스코프·부모 선언·영수증과 대조한다. 교체·폐기 후 새 실행은 재등록·재고정한다. 실행 중 폐기 여부의 실시간 조회는 없다. |
| ☑ | Minor 3 | 바이트 외 정보 노출 | §4.3.2, §5 | [21](cmc-final.pdf#page=21), [24–25](cmc-final.pdf#page=24) | [23](cmc-final-tracked.pdf#page=23), [26–27](cmc-final-tracked.pdf#page=26) | 예약 필드와 식별자 노출을 설명했다. 검색 원문은 0 B라도 공개 집합에서 크기와 동일 실행 안의 일치 관계가 드러난다. |
| ☑ | Minor 4 | 보장과 관찰의 구별 | 초록, §3.6, §4.1, §5–6 | [1](cmc-final.pdf#page=1), [17–19](cmc-final.pdf#page=17), [24](cmc-final.pdf#page=24), [25](cmc-final.pdf#page=25) | [1](cmc-final-tracked.pdf#page=1), [17](cmc-final-tracked.pdf#page=17), [18–19](cmc-final-tracked.pdf#page=18), [26](cmc-final-tracked.pdf#page=26), [27](cmc-final-tracked.pdf#page=27) | 가정에 따른 보장과 단일 사례의 관찰을 구분했다. 독립 키 보관, 실제 관측 보류 후 복구, 다기관 경합은 시험하지 않았다. |

### R2 · 원장 7건을 검토 항목 9개로 구분

| 확인 | 원장 항목 | 지적 | 위치 | Clean | Tracked | 반영한 내용과 한계 |
|---|---|---|---|---|---|---|
| ☑ | General | 이력과 보고의 판정 분리 | 식 (6)–(8), §4.2, 표 8 | [15–16](cmc-final.pdf#page=15), [19–20](cmc-final.pdf#page=19), [20](cmc-final.pdf#page=20) | [15–16](cmc-final-tracked.pdf#page=15), [21](cmc-final-tracked.pdf#page=21), [22](cmc-final-tracked.pdf#page=22) | 발권 결과를 바꿔 그대로 기록하면 F/V/V다. 같은 관측과 규칙을 준 네 형식의 주장 판정은 일치했다. |
| ☑ | 지적 1 | 동일 키로 다시 서명한 이력 | 명제 2와 증명, §4.3.1, 표 9 | [17](cmc-final.pdf#page=17), [21](cmc-final.pdf#page=21) | [18](cmc-final-tracked.pdf#page=18), [22–23](cmc-final-tracked.pdf#page=22) | 전체 재작성·한 건 수정 모두 OTel V, 비앵커 서명 로그 V, 사전 기준과 대조한 이력 F였다. 독립 보관본이 있는 비교군에는 그대로 적용할 수 없다. |
| ☑ | 지적 2 | 운영자 외부의 합의 | 표 9·10, 스냅샷·등록 기록 | [21](cmc-final.pdf#page=21), [23](cmc-final.pdf#page=23) | [22](cmc-final-tracked.pdf#page=22), [23](cmc-final-tracked.pdf#page=23), [24](cmc-final-tracked.pdf#page=24), [25](cmc-final-tracked.pdf#page=25) | Sepolia 모의 비교에는 7 tx를 썼다. GPT·Qwen·Gemini는 각각 첫 정상 스냅샷을 재사용해 추가 0 tx였다. 공개 체인에 등록하고 오프체인에서 대조했다. |
| ☑ | 지적 3a | 그림 4의 번들 구성 | §4.1 자료 문단, 그림 4(a) | [18](cmc-final.pdf#page=18), [22](cmc-final.pdf#page=22) | [19](cmc-final-tracked.pdf#page=19), [24](cmc-final-tracked.pdf#page=24) | 정상 4건과 발권 바꿔치기 4건이다. 각 번들에 이벤트 36개, 스코프 3개가 있다. |
| ☑ | 지적 3b | 반복 수와 분산 | 그림 4(b), 표 10·11, 지연 요약 | [22](cmc-final.pdf#page=22), [23](cmc-final.pdf#page=23), [24](cmc-final.pdf#page=24) | [24](cmc-final-tracked.pdf#page=24), [25](cmc-final-tracked.pdf#page=25), [26](cmc-final-tracked.pdf#page=26) | Anvil은 모델·정책별 10회다. Sepolia 실제 모델은 각각 정상 5회와 바꿔치기 1회다. 표 10의 Sepolia 모의 행은 각 1회다. 반복 행에 중앙값·IQR, 표 10의 Anvil 가스에 표본 SD를 제시했다. |
| ☑ | 지적 4 | 정상 `scope_close` 오류 | 식 (7), §4.4.1, 그림 4 | [15](cmc-final.pdf#page=15), [22](cmc-final.pdf#page=22) | [16](cmc-final-tracked.pdf#page=16), [23–24](cmc-final-tracked.pdf#page=23), [24](cmc-final-tracked.pdf#page=24) | 기존 8건에서 `per_event`와 `scope_close`는 정책 일치 시 각각 8/8 V였다. 종결 이력에 이벤트별 정책을 요구하면 8/8 I(`missing_checkpoint`)였다. |
| ☑ | 지적 5a | 암호 명세와 컨트랙트 | §3.4 기본 요소, §3.4.4 | [11](cmc-final.pdf#page=11), [14](cmc-final.pdf#page=14) | [12](cmc-final-tracked.pdf#page=12), [14–15](cmc-final-tracked.pdf#page=14) | SHA-256, Ed25519, EVM 거래용 secp256k1을 구분했다. `IntegrityRegistry.sol`은 `publishPackage`로 등록하고 `PackagePublished`를 남긴다. 서명 검사는 오프체인에서 한다. |
| ☑ | 지적 5b | 보안 논증과 코드 접근 | §3.6, 표 6, 자료 공개문 | [17](cmc-final.pdf#page=17), [18](cmc-final.pdf#page=18), [26](cmc-final.pdf#page=26) | [17–18](cmc-final-tracked.pdf#page=17), [18](cmc-final-tracked.pdf#page=18), [28](cmc-final-tracked.pdf#page=28) | 명제별 증명과 재생 절차를 제시했다. 공개용 저장소의 SHA-256 186/186, 오프라인 재생 50/50, pytest 237건, Foundry 7건을 확인했다. 원고의 영구 URL은 미확정이다. |
| ☑ | 결론 필수요건 | 독립 체인 비교와 오판 해명 | 표 9, 그림 4, §6 | [21](cmc-final.pdf#page=21), [22](cmc-final.pdf#page=22), [25](cmc-final.pdf#page=25) | [22–23](cmc-final-tracked.pdf#page=22), [24](cmc-final-tracked.pdf#page=24), [27](cmc-final-tracked.pdf#page=27) | 세 모델 모두 Sepolia 기준과 충돌하는 재서명 이력은 F였다. 정상 종결의 오판은 정책별 재검증으로 바로잡았다. 결론에 통합 272 tx와 예비 14 tx를 구분했다. |

### 대조 자료

- [Track A 검증 기록](file:///tmp/cmc-track-a-RZyYYcN9/track_a_verified.md) · [공개용 저장소 실험 기록](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/EXPERIMENT_LOGS.md) · [동결 지표](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/cmc_metrics_frozen.json) · [거래·잔액 대조](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/sepolia-live-llm-11155111/reconciliation.json)
- [보안 테스트 결과](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/reports/security_properties_unit_tests.json) · [8개 번들 보고서](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/reports/legacy_8bundles_report.json) · [공개용 저장소 안내](file:///Users/nooyom/agent/verifiable-mas-public/README.md)
- 공개용 [매니페스트](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/manifest.json)의 SHA-256을 다시 계산했다. 재생·테스트 결과는 기존 [오프라인 실행 기록](file:///tmp/cmc-c2.fuQ7ybtU/public-offline)과 [테스트 기록](file:///tmp/cmc-c2.fuQ7ybtU/public-final-gate)을 대조했다. 이 검수에서 실험을 다시 실행하지 않았다. 임시 경로의 작업 기록은 이 컴퓨터에서만 열 수 있다.

## 4. 2027년 1월 4일 제출 전

### 교수님과 결정할 사항

- [ ] 전체 수정 방향과 심사 의견 19건에 대한 대응 범위가 적절한가?
- [ ] 암호학적 기본 요소를 §3.4 도입부에 두고 구현 선택은 §3.4.4에서 설명할 것인가?
- [ ] 공개 GitHub URL을 자료 공개문에 언제 반영할 것인가?
- [ ] `IntegrityRegistry.sol`의 등록 부분을 짧은 부록으로 추가할 것인가?

### 저자 최종 확인

- [ ] 공개 시점에 맞춰 [공개용 저장소](file:///Users/nooyom/agent/verifiable-mas-public/)의 외부 접근을 확인하고 [cmc-final.tex](cmc-final.tex) 97행 자료 공개문에 실제 상태를 반영한다. 현재 원고는 최종 출판 단계에서 영구 URL을 확정한다고 명시한다.
- [ ] 추가 편집이 있으면 두 PDF 쪽수와 인용 순서, 저자가 작성한 심사 답변의 쪽수를 다시 대조한다.
- [ ] 이 검수표와 [3분 요약](quick_digest_for_me_ko.md), [한국어 대조본](cmc-final-tracked_ko.md)은 저자 확인용으로 남긴다.
