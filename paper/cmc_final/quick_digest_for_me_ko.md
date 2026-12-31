# CMC · 3분 복습

[Clean 28쪽](cmc-final.pdf) · [Tracked ver_2 31쪽](cmc-final-tracked.pdf) · [변경·심사 검수표](v2_changes_check_ko.md)　아래 쪽수는 Tracked 기준이다.

1. **문제**　예약 에이전트가 발권 번호를 바꿔 말하고 그 거짓말까지 정확히 기록할 수 있다.
2. **제안**　판매자 관측으로 주장을, 사전에 고정한 원장 기록으로 이력을, 응답 커밋을 열어 수신 바이트를 검증한다.
3. **결과**　발권 번호 바꿔치기는 **F/V/V**. 보고는 판매자 관측과 달랐고, 이력과 수신 바이트는 각각 검사를 통과했다.

## 1–6장 지도

```text
왜 필요한가 → 기존 방법의 빈틈 → 무엇을 대조하나
    1장             2장               3장
                                       ↓
  다음 연구  ←   어디까지 믿나   ←   실험 결과
    6장             5장               4장
```

| 장 | 한 줄 역할 | 쪽 |
|---|---|---:|
| 1 서론 | 운영자 밖에 증거를 남기는 이유 | [1–3](cmc-final-tracked.pdf#page=1) |
| 2 관련 연구 | 표 1의 다섯 기준으로 기존 방법 비교 | [3–6](cmc-final-tracked.pdf#page=3) |
| 3 구조 | 관측자·보관자·검증기의 역할 | [6–18](cmc-final-tracked.pdf#page=6) |
| 4 실험 | 바꿔치기·이력 재작성·누락·비용 측정 | [18–26](cmc-final-tracked.pdf#page=18) |
| 5 논의 | 최초 관측, 공개 범위, 단일 장비의 한계 | [26–27](cmc-final-tracked.pdf#page=26) |
| 6 결론 | 확인한 결과와 향후 연구 구분 | [27](cmc-final-tracked.pdf#page=27) |

## 3장만 한눈에

```text
수직   부모 ──자식 선언──> 자식     루트 봉인에 하위 종결값 결합
수평   호출자 <─교환 진술─> 수신자   같은 메시지 커밋으로 대조

              공개 이벤트 + 서명 영수증
                ├─ 오프체인 Merkle-DAG   → 선행 관계와 종결
                └─ 누적 RFC 9162 루트    → 지정 시점에 온체인 등록
                   원문과 솔트는 오프체인에 보관
```

| 판정 표기 순서 | 대조할 두 가지 |
|---|---|
| ① `v_claim` | 에이전트의 보고 ↔ 상대방이 확정한 결과 |
| ② `v_hist` | 제출된 이력·선언된 자식 ↔ 분쟁 전에 고정한 체크포인트 |
| ③ `v_bind` | 받은 바이트 ↔ 봉인이 선택한 응답 커밋의 개방값. 이력 V가 선결 조건 |

**V** 일치 · **F** 모순 · **I** 증거 부족 · **ERROR** 입력 모호성 등으로 판정 오류

## 자주 나올 질문 7개

**1. LLM 추론은 왜 zkML로 증명하지 않았나?**　[§2.3](cmc-final-tracked.pdf#page=4) · [p.12](cmc-final-tracked.pdf#page=12)  
분쟁의 쟁점은 발급값과 수신값의 일치 여부다.  
경계의 메시지와 영수증을 검사한다. 모델 내부 계산은 범위 밖이다.

**2. 로컬 서명 로그에 블록체인을 더한 이유는?**　[표 9](cmc-final-tracked.pdf#page=22)  
동일 키 재작성은 **V/V/F**였다. OTel / 비앵커 서명 로그 / 제안법의 이력 검사 순이다.  
차이는 분쟁 전 등록값과의 대조다. 비교군도 원본·루트를 독립 보관하면 조건이 달라진다.

**3. 여행 사례 하나로 무엇을 시험했나?**　[p.19](cmc-final-tracked.pdf#page=19)  
분기·취합 → 사용자 승인 → 발급 영수증 → 수신함 마감 후 전달 확인.  
한 흐름에서 네 경계와 표 6의 적대적 유형 7개를 시험했다.

**4. 왜 RTX 5090 한 대인가?**　[p.19](cmc-final-tracked.pdf#page=19) · [p.25–26](cmc-final-tracked.pdf#page=25)  
Anvil 실제 모델 실험은 키가 다른 6개 프로세스를 루프백 TCP로 연결해 외부망 변동을 줄였다.  
클라우드 API와 Sepolia 지연을 따로 쟀다. Sepolia의 실제 모델 통합 표본은 ASGI 18회다. 다기관 경합은 미측정이다.

**5. 왜 판매자와 수신함은 모의 서비스인가?**　[p.19](cmc-final-tracked.pdf#page=19) · [p.26](cmc-final-tracked.pdf#page=26)  
상용 서비스에서 기밀 자료와 서명된 관측을 얻기 어려워 모의 환경에서 제출·보류를 통제했다.  
초기 Firecrawl 검색, 클라우드 API, Sepolia는 실측했다. 반복 검색은 카탈로그로 고정했다.

**6. 후속 연구의 우선순위는?**　[§6](cmc-final-tracked.pdf#page=27)  
먼저 전용 하드웨어에 의존하지 않고 사용자가 직접 검증할 수 있는 방법을 연구한다. zkTLS·zkVM과 3축 규칙의 형식 검증이 대상이다.  
다기관 증거 보류·복구, 비수탁 키 관리, ERC-4337·L2·x402 연동은 배포 단계의 후속 과제다.

**7. 상대방(counterpart)이 없거나 공모하면?**　[표 4](cmc-final-tracked.pdf#page=8)  
결정적 관측이 없으면 주장은 **INSUFFICIENT**로 보류한다. 이력은 별도 검사한다.  
서명 전 공모는 A1을 깨뜨린다. 원장만으로 처음부터 거짓인 관측을 걸러낼 수 없다.

## 숫자 10개만 기억하기

| # | 즉답 | 조건과 근거 |
|---:|---|---|
| 1 | **647/698줄 · 92.69%** | 초판과 동일 순서로 보존한 TeX 5개 파일. 이동 포함 658/698줄(94.27%) |
| 2 | **37개 · 14/14** | 기준 벡터 수 · 일치성 테스트 통과 수 [측정 근거](cmc-final-tracked.pdf#page=19) |
| 3 | **각 7/7 · 13/13** | 모의·Qwen 종단 간 시나리오 · [표 6](cmc-final-tracked.pdf#page=18)의 유형 등을 다룬 [보안 테스트](cmc-final-tracked.pdf#page=19) |
| 4 | **Anvil 90/90 V/V/V** | 실제 모델 3종 × 정책 3종 × 10회 [결과](cmc-final-tracked.pdf#page=26) |
| 5 | **Sepolia 272 / 286 tx** | 모의 146 + 실제 모델 126이 통합 표본. 예비 14건을 더하면 완료 286건 [§6](cmc-final-tracked.pdf#page=27) |
| 6 | **126 tx = 42 × 3** | 모델별 정상 5회 + 바꿔치기 1회, 매회 7 tx. [동일 키 재작성](cmc-final-tracked.pdf#page=23)은 추가 0 tx |
| 7 | **−32.8% / −91.2%** | Sepolia 모의 가스 절감률. 이벤트별 대비 전이 / 종결. 정책별 가스는 Anvil 모의 중앙값의 3.48–3.50배 [그림 4](cmc-final-tracked.pdf#page=24) |
| 8 | **Rec+Ver 43–80 ms** | [표 11](cmc-final-tracked.pdf#page=25) 전체 행(모의 포함)의 기록+검증. 실제 LLM 호출은 1.2–2.5 s |
| 9 | **Anchor 177–215 s / Wall 181–219 s** | Sepolia 실제 모델, 확인 2회 기준. 7 tx 앵커링이 전체 시간 대부분을 차지 [요약](cmc-final-tracked.pdf#page=26) |
| 10 | **0.035% / 138 B / 0 B** | 초기 예약 경계 두 건의 공개율 / 후속 예약 한 건 / 검색 원문. 집합 정보는 노출 [§4.3.2](cmc-final-tracked.pdf#page=23) |

## Sepolia에서 세 모델이 보인 결과

GPT·Qwen·Gemini 모두 `scope_close`로 실행했다. 정상 15회와 바꿔치기 3회에서 재시도는 0회였다.

| 사례 | 결과 | 읽는 순서 |
|---|---|---|
| 정상 | **15/15 V/V/V** | 주장 / 이력 / 응답 바이트, 모델별 5/5 |
| 발권 번호 바꿔치기 | **3/3 F/V/V** | 같은 3축 중 주장만 F · `ticket_mismatch` |
| 동일 키 재작성 | **3/3 V/V/F** | [표 9](cmc-final-tracked.pdf#page=22)의 세 방법 중 제안법의 이력만 F · `checkpoint_equivocation` |

- [첫 정상 실행의 스냅샷](cmc-final-tracked.pdf#page=23)을 재사용했다. GPT `12440875`, Qwen `12446941`, Gemini `12447031`.
- [레지스트리](cmc-final-tracked.pdf#page=25) `0x3982b16753cdf4acfa41b8f478b76d2d3ecb5d92` · 블록 `12447104`에서 `publicationCount() = 289`.
- 누계는 완료 286건과 중단된 실행의 게시 3건을 더한 값이다. 배포는 별도다. 잔액 0.099856975639 ETH(반올림), 대조 차이 **0 wei**.
- [verifiable-mas-public](file:///Users/nooyom/agent/verifiable-mas-public/) `f4b0a0de` · SHA-256 **186/186** · 오프라인 재생 **50/50** · pytest 237건 · Foundry 7건. [실험 기록](file:///Users/nooyom/agent/verifiable-mas-public/reproducibility/EXPERIMENT_LOGS.md)

## 교수님께 전달하기 전

- [x] **Sepolia 통합 완료**　Qwen·Gemini도 GPT와 같은 정상 `n=5`, `ticket_substitution` 1회, `same_key` 재검증 1회. [표 9](cmc-final-tracked.pdf#page=22) · [표 11](cmc-final-tracked.pdf#page=25)
- [x] **그림 4 복원**　원래의 간결한 짙은 슬레이트색 도표로 정리했다. [p.24](cmc-final-tracked.pdf#page=24)
- [x] **§6 복원**　사용자가 소프트웨어만으로 신뢰를 최소화하는 연구를 배포 확장보다 먼저 제시했다. [p.27](cmc-final-tracked.pdf#page=27)

### 교수님과 결정할 네 가지

- [ ] 전체 수정 방향과 [심사 의견 19건 대응](v2_changes_check_ko.md)이 충분한가?
- [ ] 암호학적 기본 요소를 [§3.4 도입부](cmc-final-tracked.pdf#page=12)에 두고 구체 구현은 [§3.4.4](cmc-final-tracked.pdf#page=14)에 두는 구성이 적절한가?
- [ ] 공개 GitHub URL을 [자료 공개문](cmc-final-tracked.pdf#page=28)에 언제 넣을 것인가?
- [ ] [컨트랙트 설명](cmc-final-tracked.pdf#page=14)에 더해 `IntegrityRegistry.sol` 등록 부분을 짧은 부록으로 실을 필요가 있는가?
