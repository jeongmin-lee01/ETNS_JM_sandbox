# 개발요청서 (PRD) — 전자결재 업무 실습 프로그램 「Junior Sandbox」

| 항목 | 내용 |
|---|---|
| 문서 버전 | v1.0 (초안) |
| 작성일 | 2026-12-07 |
| 프로젝트 경로 | `C:\Users\etners\Desktop\프로젝트\junior-sandbox` |
| 기술 스택 | Python 3.11+ / Flask 3.x / SQLite 3 |
| 상태 | 검토 요청 |

---

## 1. 개요

### 1.1 배경
신입사원·주니어 실무자는 입사 후 그룹웨어 전자결재(품의서, 전표, 지출결의서 등)를 처음 접하며, 결재선 지정 오류·증빙 누락·계정과목 오입력 등 반복적인 실수를 겪는다. 실제 운영 시스템에서 연습하는 것은 위험하므로, **실제 기업 그룹웨어와 유사한 환경에서 안전하게 반복 실습할 수 있는 샌드박스**가 필요하다.

### 1.2 목적
- 실제 그룹웨어와 유사한 UI/프로세스로 전자결재 문서 작성·상신·승인·반려·재상신 전 과정을 실습한다.
- 가상 조직도와 직급별 결재 권한을 통해 **결재선 구성 원리**를 체득한다.
- 실무 시나리오 기반 과제와 **문서 작성 오류 자동 검증**으로 즉각적인 피드백을 제공한다.
- 관리자(교육 운영자)는 실습 현황·결재 이력을 조회하고 업무 알림을 받는다.

### 1.3 범위
| 포함 (In Scope) | 제외 (Out of Scope) |
|---|---|
| 품의서·전표·지출결의서 등 결재 문서 작성/관리 | 실제 회계 시스템(ERP) 연동 |
| 가상 조직도·직급·결재 권한 관리 | 실제 SSO/LDAP 연동 |
| 상신·승인·반려·재상신·회수·합의·전결 프로세스 | 전자서명 인증서(공인인증) |
| 교육자/관리자 계정 분리, 문서함, 이력, 알림 | 모바일 앱(반응형 웹으로 대체) |
| 실습 시나리오 및 오류 검증, 채점 | 이메일/메신저 외부 발송 (v2 검토) |

---

## 2. 사용자 정의

> ⚠️ **용어 확인 필요**: 요청서의 "교육자/관리자 계정 분리"를 아래와 같이 해석하였다. 의도와 다르면 수정 요청 바람.

| 역할 | 코드 | 설명 | 주요 권한 |
|---|---|---|---|
| **교육자(실습자)** | `TRAINEE` | 실습에 참여하는 교육 대상자. 가상 조직도상 하나의 사원 역할을 부여받음 | 문서 작성·상신·결재, 본인 문서함, 결재 이력, 알림, 시나리오 수행 |
| **관리자** | `ADMIN` | 교육 운영 담당자 | 조직도·직급·결재권한 설정, 문서 양식·시나리오 관리, 전체 문서/이력 조회, 실습 결과 확인, **본인 문서함·결재 이력·업무 알림** |
| 가상 사원(NPC) | `VIRTUAL` | 로그인하지 않는 가상 결재자 | 자동 결재 봇이 규칙에 따라 승인/반려 처리 |

- 한 교육자는 실습 시 가상 조직의 특정 직원(예: 영업1팀 사원 "김신입")으로 매핑된다.
- 결재선의 상위 결재자는 **다른 교육자** 또는 **가상 사원(자동 결재 봇)** 으로 지정할 수 있어, 혼자서도 전 과정 실습이 가능하다.

---

## 3. 기능 요구사항

우선순위: **P0** = MVP 필수, **P1** = 1차 릴리스 권장, **P2** = 차기 검토

### 3.1 인증 및 계정 (AUTH)
| ID | 요구사항 | 우선순위 |
|---|---|---|
| AUTH-01 | 아이디/비밀번호 로그인, 로그아웃 (비밀번호는 `werkzeug.security` 해시 저장) | P0 |
| AUTH-02 | 역할(TRAINEE/ADMIN)에 따라 로그인 후 진입 화면·메뉴 분리 | P0 |
| AUTH-03 | 관리자 페이지(`/admin/*`)는 ADMIN만 접근, 그 외 403 | P0 |
| AUTH-04 | 관리자가 교육자 계정 일괄 생성(CSV 업로드) 및 비밀번호 초기화 | P1 |
| AUTH-05 | 최초 로그인 시 비밀번호 변경 강제 | P2 |

### 3.2 가상 조직도 및 결재 권한 (ORG)
| ID | 요구사항 | 우선순위 |
|---|---|---|
| ORG-01 | 회사 > 본부 > 부서 > 팀의 트리형 조직도 CRUD | P0 |
| ORG-02 | 직급 관리: 사원·주임·대리·과장·차장·부장·이사·상무·전무·대표이사 (순위값 보유) | P0 |
| ORG-03 | 직책 관리: 팀원·팀장·본부장·대표 (직급과 별도) | P0 |
| ORG-04 | 사원 등록: 이름, 소속, 직급, 직책, 계정 매핑(교육자 or 가상) | P0 |
| ORG-05 | **결재 권한 매트릭스**: 문서유형 × 금액구간 × 최종결재 직책 설정 (예: 지출 100만원 미만 팀장 전결, 1,000만원 미만 본부장, 이상 대표이사) | P0 |
| ORG-06 | 조직도 트리 화면에서 사원 검색 및 결재선 지정 시 선택 | P0 |
| ORG-07 | 기본 시드 데이터: 가상 회사 "이트너스(주)" 조직도 30~50명 자동 생성 | P0 |
| ORG-08 | 부재/대결자 설정 (결재자 부재 시 대리 결재) | P2 |

### 3.3 전자결재 문서 (DOC)
#### 3.3.1 지원 문서 유형 (MVP)
| 문서 | 주요 입력 항목 |
|---|---|
| **품의서** | 제목, 품의 목적, 내용(리치텍스트), 예상 금액, 시행일, 첨부 |
| **지출결의서** | 제목, 지출일, 지출 항목 테이블(적요·계정과목·금액·부가세·거래처), 합계, 결제수단(법인카드/계좌이체/현금), 증빙 유형(세금계산서/카드영수증/간이영수증), 관련 품의서 연결 |
| **전표(일반전표)** | 전표일자, 차변/대변 라인(계정과목·금액·적요·부서), 차대 합계 |
| 휴가신청서 | 휴가 종류, 기간, 사유 (P1) |
| 출장신청서/출장보고서 | 출장지, 기간, 목적, 경비 예산 (P1) |

| ID | 요구사항 | 우선순위 |
|---|---|---|
| DOC-01 | 문서 양식은 DB의 JSON 스키마(`form_schema`)로 정의 → 관리자가 필드 추가/수정 가능 | P0 |
| DOC-02 | 문서 작성 화면: 양식 선택 → 본문 입력 → 결재선 지정 → 임시저장/상신 | P0 |
| DOC-03 | 임시저장 및 이어서 작성 | P0 |
| DOC-04 | 첨부파일 업로드 (확장자·용량 제한: pdf/jpg/png/xlsx, 10MB) | P0 |
| DOC-05 | 문서번호 자동 채번: `{부서코드}-{유형코드}-{YYYY}-{일련번호}` (예: `SAL1-EXP-2026-0001`) | P0 |
| DOC-06 | 지출결의서 ↔ 품의서 연결(참조 문서) 및 품의 금액 초과 여부 표시 | P1 |
| DOC-07 | 문서 인쇄용 화면(결재란 도장 표시 포함) | P1 |
| DOC-08 | 계정과목 마스터(복리후생비, 접대비, 여비교통비, 소모품비, 회의비 등) 관리 | P0 |

### 3.4 전자결재 프로세스 (APV)
#### 3.4.1 결재선 구성
- 결재 유형: **결재(순차)**, **합의(협조)**, **참조**, **수신/열람**
- 결재선은 기안자 기준으로 **권한 매트릭스에 따른 기본 결재선 자동 추천** → 사용자가 수정 가능
- 결재선 즐겨찾기 저장 (P1)

#### 3.4.2 문서 상태 전이
```
                ┌──────────── 회수 ────────────┐
                ▼                              │
 [임시저장] ──상신──▶ [결재진행] ──최종승인──▶ [결재완료]
                        │   ▲        │
                      반려  │        └─시나리오 연결 문서→ [관리자 검토] ──관리자 승인──▶ [결재완료]
                        ▼   │                                   │
                     [반려] ──재상신──┘                         └──관리자 반려──▶ [반려] (재상신 가능)
```

| 상태 코드 | 설명 |
|---|---|
| `DRAFT` | 임시저장 |
| `IN_PROGRESS` | 결재 진행중 (현재 결재 순번 보유) |
| `ADMIN_REVIEW` | 봇/결재선은 통과했으나 관리자 수기 검토 대기 (시나리오 연결 문서에만 사용) |
| `APPROVED` | 최종 승인 완료 |
| `REJECTED` | 반려됨 (결재자/봇/관리자 모두 가능) |
| `WITHDRAWN` | 기안자 회수 (첫 결재자 미처리 시에만 가능) |

| ID | 요구사항 | 우선순위 |
|---|---|---|
| APV-01 | **상신**: 필수값·오류 검증 통과 후 결재선 첫 번째 결재자에게 전달 | P0 |
| APV-02 | **승인**: 의견 입력(선택) 후 다음 결재자로 이동, 마지막이면 `APPROVED` | P0 |
| APV-03 | **반려**: 반려 사유 필수 입력, 문서 `REJECTED` 및 기안자 알림 | P0 |
| APV-04 | **재상신**: 반려 문서를 복사·수정하여 재상신. 원문서와 연결(버전 이력) 유지 | P0 |
| APV-05 | **회수**: 첫 결재자가 열람/처리 전이면 기안자가 회수 가능 | P1 |
| APV-06 | **전결**: 권한 매트릭스상 전결권자가 승인 시 이후 결재 생략 처리 | P1 |
| APV-07 | **합의**: 합의자 동의/부동의 처리, 부동의 시 반려와 동일 흐름 | P1 |
| APV-08 | **자동 결재 봇**: 가상 결재자는 `bot_mode`에 따라 자동 처리 — `strict`는 검증 경고(WARNING)가 있으면 사유를 적어 반려, 그 외는 승인. ERROR는 상신 단계에서 이미 차단됨 | P0 |
| APV-09 | 결재 시 결재자 본인 차례인지 서버에서 검증 (동시성·권한 체크) | P0 |
| APV-10 | 모든 액션은 결재 이력 테이블에 기록 (누가/언제/무엇을/의견) | P0 |
| APV-11 | **관리자 수기 검토**: 시나리오 연결 문서(`scenario_attempt_id` 보유)는 최종 결재 승인 시 `APPROVED`가 아닌 `ADMIN_REVIEW`로 전이. 관리자는 "검토 대기함"에서 사유를 적어 승인/반려. 관리자 반려는 `REJECTED`로 흘러 기존 재상신 플로우에 합류 | P0 |

### 3.5 문서함 (BOX) — 교육자·관리자 공통
| 문서함 | 내용 |
|---|---|
| 결재 대기함 | 내가 지금 처리해야 할 문서 |
| 결재 진행함 | 내가 기안했거나 결재한 문서 중 진행중 |
| 기안함 | 내가 기안한 전체 문서 |
| 결재 완료함 | 최종 승인된 문서 |
| 반려함 | 반려된 내 문서 |
| 참조/수신함 | 참조·수신자로 지정된 문서 |
| 임시보관함 | 임시저장 문서 |

| ID | 요구사항 | 우선순위 |
|---|---|---|
| BOX-01 | 위 문서함 목록 (페이지네이션 20건, 최신순) | P0 |
| BOX-02 | 검색 필터: 기간, 문서유형, 상태, 제목, 기안자, 문서번호 | P0 |
| BOX-03 | 미확인 문서 굵게 표시 및 메뉴 옆 건수 배지 | P0 |
| BOX-04 | **관리자 전용 "전체 문서함"**: 모든 교육자 문서 조회(읽기 전용) | P0 |
| BOX-06 | **관리자 전용 "검토 대기함"**: `ADMIN_REVIEW` 상태 문서 목록. 사이드바에 대기 건수 배지 | P0 |
| BOX-05 | 목록 엑셀 다운로드 | P2 |

### 3.6 결재 이력 조회 (HIST)
| ID | 요구사항 | 우선순위 |
|---|---|---|
| HIST-01 | 문서 상세 하단에 결재 타임라인 (상신→승인→반려→재상신 …, 의견 포함) | P0 |
| HIST-02 | 재상신 문서의 이전 버전 비교 보기 (변경 필드 하이라이트) | P1 |
| HIST-03 | 관리자: 사용자별/기간별 결재 이력 조회 및 통계 (상신 건수, 반려율, 평균 처리 시간). "교육자별 통계" 표는 TRAINEE 역할만 집계(관리자 자신은 교육 대상이 아니므로 제외) | P0 |
| HIST-04 | 관리자: 관리 작업 감사 로그 (조직도·권한·양식 변경 기록) | P1 |

### 3.7 업무 알림 (NOTI) — 교육자·관리자 공통
| ID | 요구사항 | 우선순위 |
|---|---|---|
| NOTI-01 | 이벤트 알림: 결재 요청 도착, 승인됨, 반려됨, 최종 완료, 참조 지정 | P0 |
| NOTI-02 | 상단 헤더 종 아이콘 + 미읽음 배지, 드롭다운 목록, 클릭 시 해당 문서로 이동 | P0 |
| NOTI-03 | 읽음/모두 읽음 처리 | P0 |
| NOTI-04 | 갱신 방식: 30초 폴링(`/api/notifications/unread-count`) — MVP | P0 |
| NOTI-05 | **관리자 업무 알림**: 시나리오 제출 완료, 교육자 오류 다발(동일 오류 3회 이상), 결재 지연(24시간 미처리) | P1 |
| NOTI-06 | 실시간 푸시(SSE) 전환 | P2 |

### 3.8 실습 시나리오 (SCN)
| ID | 요구사항 | 우선순위 |
|---|---|---|
| SCN-01 | 관리자가 시나리오 등록: 제목, 난이도, 배경 설명, 요구 문서 유형, 정답 조건(필수 값·결재선·금액 등), 제한 시간 | P0 |
| SCN-02 | 교육자 시나리오 목록·상세 → "실습 시작" 시 해당 양식으로 문서 작성 화면 진입 | P0 |
| SCN-03 | 제출(상신) 시 정답 조건 대비 자동 채점 (항목별 통과/실패 + 점수) | P0 |
| SCN-04 | 관리자: 시나리오별 교육자 수행 현황·점수 대시보드 | P0 |
| SCN-05 | 단계형 시나리오(사이클): 품의서 승인 → 지출결의서 작성 → 전표 발행 연결 과제. 교육자 목록 화면에서 사이클 단계 카드와 단일 시나리오 카드는 동일한 카드 컴포넌트(난이도·양식 뱃지 + 제목 + 학습 포인트 + 상태/점수 + 바닥 버튼)를 사용. 사이클 단계에는 추가로 **단계 번호 뱃지**와 **기간 힌트 뱃지(`CycleTemplate.steps[].day_hint`)** 노출 | P1 |
| SCN-06 | 힌트 보기(감점) 기능 | P2 |

**기본 제공 시나리오 예시 (시드 데이터)**
| # | 시나리오 | 문서 | 학습 포인트 |
|---|---|---|---|
| 1 | 팀 회식비 35만원 법인카드 결제 | 지출결의서 | 계정과목(복리후생비), 카드영수증 증빙, 팀장 전결 |
| 2 | 거래처 접대 식사 52만원 | 지출결의서 | 접대비 계정, 참석자·목적 기재, 금액 구간별 결재선 |
| 3 | 노트북 5대 구매 품의 (750만원) | 품의서 | 견적서 첨부, 본부장 결재, 재무팀 합의 |
| 4 | 시나리오 3 승인 후 구매대금 지급 | 지출결의서 → 전표 | 품의서 연결, 세금계산서, 차대 일치 |
| 5 | 부산 출장 교통비·숙박비 정산 | 지출결의서 | 여비교통비, 증빙 누락 시 반려 → 재상신 |
| 6 | 의도적 반려 시나리오 | 지출결의서 | 봇이 반려 → 사유 확인 후 수정·재상신 |

### 3.9 문서 작성 오류 검증 (VAL)
검증은 **상신 시점(서버)** 에 필수 수행하고, 작성 중 **실시간(클라이언트 JS)** 으로 보조 표시한다.

| ID | 검증 규칙 | 수준 | 우선순위 |
|---|---|---|---|
| VAL-01 | 필수 항목 누락 (제목, 지출일, 금액 등) | 오류(상신 차단) | P0 |
| VAL-02 | 지출 항목 합계 ≠ 총액 | 오류 | P0 |
| VAL-03 | 전표 차변 합계 ≠ 대변 합계 | 오류 | P0 |
| VAL-04 | 결재선이 권한 매트릭스상 최종 결재권자에 미달 (예: 500만원인데 팀장까지만) | 오류 | P0 |
| VAL-05 | 결재선 순서 역전 (상위 직급이 하위 직급보다 앞) | 오류 | P0 |
| VAL-06 | 기안자 본인을 결재자로 지정 | 오류 | P0 |
| VAL-07 | 증빙 유형 미선택 또는 일정 금액(3만원) 초과 시 간이영수증 사용 | 경고 | P0 |
| VAL-08 | 계정과목과 적요 불일치 의심 (키워드 규칙: "식대·회식"→복리후생비/회의비, "택시·KTX"→여비교통비) | 경고 | P1 |
| VAL-09 | 지출일이 미래 날짜 또는 90일 초과 과거 | 경고 | P1 |
| VAL-10 | 연결된 품의서 금액 초과 지출 | 경고 | P1 |
| VAL-11 | 부가세 계산 오류 (공급가액 × 10% ± 1원) | 경고 | P1 |
| VAL-12 | 첨부파일 누락 (증빙 필수 문서) | 오류 | P0 |

- 검증 규칙은 `validation_rules` 테이블에 저장하여 관리자가 활성/비활성·메시지 수정 가능 (P1).
- 오류는 해당 입력 필드 옆에 빨간색, 경고는 주황색으로 표시. 경고는 "확인 후 상신" 가능.
- 모든 검증 결과는 `validation_logs`에 저장하여 교육자별 오류 통계에 활용.

### 3.11 온보딩 (ONB)
신규 입사자(교육자)가 로그인 후 가장 먼저 접하는 **허브 페이지**. 전자결재 실습에 들어가기 전에 "이 회사가 어떻게 돌아가는가"를 익히는 공간이다. **회사 매뉴얼과 인수인계서는 온보딩 홈 한 페이지에 탭으로 통합**되고, 시뮬레이션은 온보딩의 하위 기능으로서 별도 페이지에서 실습을 진행한다.

| 기능 | 위치 | 성격 | 핵심 내용 |
|---|---|---|---|
| **회사 매뉴얼** | `/onboarding` → 기본 탭 | 읽기 전용 | 이트너스(주) 소개, 조직도, 전자결재 기본 규정, 결재 권한 매트릭스, 계정과목 사용 가이드, 복리후생 규정, 계약서 작성 원칙 |
| **인수인계서** | `/onboarding` → 두 번째 탭 | 읽기 전용 | 가상 전임자가 신규 입사자에게 남긴 담당업무·거래처·자주 쓰는 양식·주의사항. 각 항목에서 해당 문서 작성 화면으로 바로 이동 |
| **계약서 시뮬레이션** | `/onboarding/simulations` | 실습 진입점 | 계약서 양식(EMPLOYMENT/NDA/SERVICE) 소속 시나리오 묶음. 온보딩 홈 상단 CTA 또는 사이드바에서 진입 |

| ID | 요구사항 | 우선순위 |
|---|---|---|
| ONB-01 | `/onboarding` 홈: **상단에 "계약서 시뮬레이션 바로가기" CTA 카드**(진행도 N/M 뱃지 포함), 그 아래 `[회사 매뉴얼 / 인수인계서]` 탭으로 전환 | P0 |
| ONB-02 | 회사 매뉴얼 탭: 섹션별 sticky 목차 + 본문. 조직도·결재권한 매트릭스는 실제 DB 값을 조회해 렌더(시드와 불일치 방지) | P0 |
| ONB-03 | 인수인계서 탭: 담당업무, 거래처 목록, 자주 기안하는 양식, 즐겨 쓰는 결재선, 자주 하는 실수 섹션. 양식/문서 바로가기 링크 포함 | P0 |
| ONB-04 | 시뮬레이션 묶음(별도 라우트 `/onboarding/simulations`): 계약서 양식(EMPLOYMENT/NDA/SERVICE) 소속 시나리오를 묶어서 노출 | P0 |
| ONB-05 | 좌측 사이드바 교육자 메뉴에 "온보딩" 섹션: `온보딩 홈` + `계약서 시뮬레이션` 2개만 노출 (관리자에게는 숨김) | P0 |
| ONB-06 | TRAINEE 홈 대시보드에 "신규 입사자이신가요? 온보딩 시작하기" 배너 노출(닫기 가능) | P1 |
| ONB-07 | `/onboarding#handover` 해시로 직접 진입 시 인수인계서 탭 자동 활성화 | P2 |

> ⚠️ ONB는 **실제 결재 데이터를 만들지 않는 읽기성 콘텐츠 허브**다. 시뮬레이션 진입은 기존 `/scenarios/*`·`/documents/new?form=*` 라우트로 그대로 연결하므로 결재·검증·채점 로직은 중복 없이 재사용한다.

### 3.13 매뉴얼 이해도 퀴즈 (QUIZ)
온보딩 매뉴얼을 잘 익혔는지 확인하기 위한 **AI 생성 객관식 퀴즈** 시스템. 관리자가 매뉴얼 본문을 바탕으로 AI에게 문제 세트를 생성시키고, 교육자가 풀면 자동 채점된다.

| ID | 요구사항 | 우선순위 |
|---|---|---|
| QUIZ-01 | 관리자 `/admin/quizzes`: 생성된 퀴즈 세트 목록(제목, 문항 수, 응시자 수, 평균 점수). 세트 생성/삭제/공개 토글 | P0 |
| QUIZ-02 | 관리자 "AI로 문제 생성": 주제·난이도·문항 수를 지정하면 AI가 4지선다 문항을 생성(문제·보기 4개·정답·해설 포함). 생성 즉시 미리보기로 검토 후 저장 | P0 |
| QUIZ-03 | AI 호출 레이어: Anthropic Claude 사용(기본 `claude-sonnet-4-6`). Tool use로 구조화된 JSON 출력 강제. 매뉴얼 본문은 prompt cache로 재사용. `ANTHROPIC_API_KEY` 미설정 시 룰 기반 샘플 문항 생성기로 폴백(데모 환경 안정성) | P0 |
| QUIZ-04 | 교육자 `/onboarding/quizzes`: 공개된 퀴즈 세트 목록 + 내 최고 점수. 응시 가능 횟수 제한은 없음(재응시로 학습 유도) | P0 |
| QUIZ-05 | 교육자 `/onboarding/quizzes/<id>/take`: 한 화면에 전체 문항 표시, 라디오 버튼 선택, 제출 시 서버 채점 | P0 |
| QUIZ-06 | 채점 결과 화면: 총점·맞힌 수·문항별 정오/해설 노출. 재응시 가능 | P0 |
| QUIZ-07 | 온보딩 홈에 "매뉴얼 이해도 퀴즈 풀어보기" CTA 카드 추가. 사이드바 "온보딩" 섹션에 메뉴 추가 | P0 |

**데이터 모델**: `quiz_sets`(제목·주제·난이도·생성자·is_published·created_at) · `quiz_questions`(set_id·question·choices JSON·correct_index·explanation) · `quiz_attempts`(set_id·user_id·score·total·started_at·submitted_at) · `quiz_answers`(attempt_id·question_id·chosen_index·is_correct).

### 3.12 계약서 작성 (CONTRACT)
`ONB-04`의 핵심 실습 콘텐츠이자 문서 양식(DOC)의 한 유형으로 등록된다.

| 문서 | 주요 입력 항목 | 결재 매트릭스 |
|---|---|---|
| **근로계약서** (`EMPLOYMENT`) | 근로자 인적사항, 계약 형태, 근무조건, 연봉, 조항 선택 | 본부장 결재 + 인사팀(HR) 합의 |
| **비밀유지계약서 NDA** (`NDA`) | 상대방 정보, 비밀정보 범위, 유효기간, 조항 선택 | 팀장 전결 + 총무팀(GA, 법무 역할) 합의 |
| **용역/도급계약서** (`SERVICE`) | 수급인 정보, 용역범위, 기간, 금액, 지급조건, 조항 선택 | 1,000만원 미만 팀장 / 5,000만원 미만 본부장 / 이상 대표, 모두 총무팀 합의 |

| ID | 요구사항 | 우선순위 |
|---|---|---|
| CONTRACT-01 | 신규 필드 타입 `clauses`: 필수/선택/독소 뱃지가 붙은 체크박스 리스트. 선택된 조항은 문서 본문/인쇄 시 "제N조"로 자동 번호 매김 | P0 |
| CONTRACT-02 | 계약서 전용 검증 VAL-20~26: 필수조항 누락(ERROR), 독소조항 포함(WARNING), 최저임금 미달(ERROR), 수습기간 3개월 초과(WARNING), NDA 유효기간 60개월 초과(WARNING), 계약기간 역순(ERROR), 계약직 종료일 누락(ERROR) | P0 |
| CONTRACT-03 | 채점 기준 확장: `required_clauses`(필수조항 모두 포함), `no_toxic_clauses`(독소조항 미포함) | P0 |
| CONTRACT-04 | 인쇄/상세 뷰 하단에 갑/을 당사자 블록과 직인·서명란 표시 | P0 |

### 3.10 관리자 대시보드 (ADM)
| ID | 요구사항 | 우선순위 |
|---|---|---|
| ADM-01 | 요약 카드: 전체 교육자 수, 오늘 상신 건수, 결재 대기 건수, 평균 시나리오 점수 | P0 |
| ADM-02 | 오류 유형 TOP 10: 규칙 코드·이름과 발생 건수 바만 표시 (더미 평균시간·교육자 이름 인라인 표기 없음) | P1 |
| ADM-02a | **시나리오별 소요 시간 분포**: `ScenarioAttempt.submitted_at - started_at`을 교육자별 개별 점으로 strip plot에 표시하고, 평균을 세로선으로 겹쳐 표기(dot/strip plot). 각 행에 평균값과 표본 수(n) 노출, 점 호버 시 교육자·분 툴팁. TOP 10과 좌우 2열 배치 | P1 |
| ADM-03 | 교육자별 진척도 표 (시나리오 완료율, 점수, 반려 횟수). 행 전체에 호버 효과 + 행 어디를 눌러도 해당 교육자 결재 이력 페이지(`admin.histories`)로 이동 | P0 |
| ADM-04 | 실습 데이터 초기화 (특정 교육자/전체, 조직도·양식은 유지) | P1 |

---

## 4. 비기능 요구사항

| 구분 | 요구사항 |
|---|---|
| 성능 | 동시 사용자 50명 기준 페이지 응답 1초 이내 (사내 교육장 규모) |
| 보안 | 비밀번호 해시, CSRF 보호(Flask-WTF), 세션 쿠키 HttpOnly, 파일 업로드 확장자·MIME 검증 및 `secure_filename`, SQL은 ORM/파라미터 바인딩만 사용, 역할 기반 접근 제어 데코레이터 |
| 데이터 | SQLite WAL 모드 활성화(동시 읽기/쓰기 개선), 일 1회 DB 파일 백업 스크립트 |
| 사용성 | 실제 그룹웨어와 유사한 좌측 메뉴 + 상단 헤더 레이아웃, 반응형(태블릿 대응), 한국어 UI |
| 브라우저 | Chrome / Edge 최신 버전 |
| 유지보수 | Blueprint 단위 모듈화, PEP8, 주요 로직 단위 테스트(pytest) 커버리지 70% 이상 |
| 이식성 | Windows 로컬 실행 기준, `pip install -r requirements.txt` → `flask run` 으로 실행 |

---

## 5. 기술 설계

### 5.1 기술 스택
| 영역 | 선택 |
|---|---|
| 백엔드 | Flask 3.x, Flask-SQLAlchemy, Flask-Login, Flask-WTF, Flask-Migrate |
| DB | SQLite 3 (`instance/sandbox.db`) |
| 프론트엔드 | Jinja2 템플릿 + Bootstrap 5 + 바닐라 JS (조직도 트리: jsTree 또는 자체 구현) |
| 테스트 | pytest, pytest-flask |
| 기타 | python-dotenv (설정), openpyxl (P2 엑셀) |

### 5.2 폴더 구조
```
junior-sandbox/
├── PRD.md
├── README.md
├── requirements.txt
├── .env.example
├── run.py
├── config.py
├── instance/
│   └── sandbox.db
├── uploads/                    # 첨부파일 (gitignore)
├── app/
│   ├── __init__.py             # create_app 팩토리
│   ├── extensions.py           # db, login_manager, csrf
│   ├── models/
│   │   ├── user.py  org.py  document.py  approval.py
│   │   ├── notification.py  scenario.py  validation.py
│   ├── services/
│   │   ├── approval_service.py     # 상태 전이·결재선 처리
│   │   ├── approval_line_service.py# 권한 매트릭스 기반 결재선 추천
│   │   ├── validation_service.py   # 오류 검증 엔진
│   │   ├── scoring_service.py      # 시나리오 채점
│   │   ├── notification_service.py
│   │   └── bot_service.py          # 가상 결재자 자동 처리
│   ├── blueprints/
│   │   ├── auth/  main/  documents/  approvals/
│   │   ├── boxes/  notifications/  scenarios/  admin/
│   ├── templates/
│   └── static/ (css, js, img)
├── seeds/
│   └── seed_data.py            # 조직도·직급·양식·시나리오 초기 데이터
└── tests/
```

### 5.3 데이터 모델 (ERD 요약)

```
companies 1─* departments (self-ref parent_id)
departments 1─* employees *─1 positions(직급) / *─1 duties(직책)
employees 0..1─1 users
form_templates 1─* documents *─1 employees(기안자)
documents 1─* approval_lines *─1 employees(결재자)
documents 1─* approval_histories
documents 1─* attachments
documents 0..1─1 documents (parent_document_id: 재상신 원본 / ref_document_id: 연결 품의서)
approval_authorities (form_type, min_amount, max_amount, final_duty_id)
scenarios 1─* scenario_attempts *─1 users ─1 documents
validation_rules / validation_logs
notifications *─1 users
account_codes (계정과목)
```

### 5.4 주요 테이블 정의

**users**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| username | TEXT UNIQUE NOT NULL | 로그인 ID |
| password_hash | TEXT NOT NULL | |
| role | TEXT NOT NULL | `TRAINEE` / `ADMIN` |
| employee_id | INTEGER FK NULL | 가상 조직 사원 매핑 |
| is_active | INTEGER DEFAULT 1 | |
| created_at | DATETIME | |

**departments**: id, company_id, parent_id, name, code, sort_order
**positions(직급)**: id, name, rank (숫자 클수록 상위)
**duties(직책)**: id, name, level
**employees**: id, name, department_id, position_id, duty_id, is_virtual, bot_rule(JSON)

**form_templates**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| code | TEXT UNIQUE | `PROPOSAL`, `EXPENSE`, `VOUCHER` … |
| name | TEXT | 품의서 등 |
| form_schema | TEXT(JSON) | 필드 정의 (type, label, required, options) |
| requires_attachment | INTEGER | 증빙 필수 여부 |
| is_active | INTEGER | |

**documents**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| doc_no | TEXT UNIQUE NULL | 상신 시 채번 |
| form_template_id | FK | |
| drafter_id | FK employees | |
| title | TEXT | |
| content | TEXT(JSON) | 양식 필드 값 |
| total_amount | INTEGER | 금액(원) — 권한 판단용 |
| status | TEXT | DRAFT/IN_PROGRESS/APPROVED/REJECTED/WITHDRAWN |
| current_step | INTEGER | 현재 결재 순번 |
| parent_document_id | FK NULL | 재상신 원본 |
| ref_document_id | FK NULL | 연결 품의서 |
| version | INTEGER DEFAULT 1 | |
| scenario_attempt_id | FK NULL | |
| submitted_at / completed_at / created_at / updated_at | DATETIME | |

**approval_lines**
| 컬럼 | 타입 | 설명 |
|---|---|---|
| id | INTEGER PK | |
| document_id | FK | |
| step | INTEGER | 순번 |
| approver_id | FK employees | |
| line_type | TEXT | APPROVAL / AGREEMENT / REFERENCE / RECEIVER |
| status | TEXT | WAITING / PENDING(내 차례) / APPROVED / REJECTED / SKIPPED(전결) |
| comment | TEXT | |
| read_at / acted_at | DATETIME | |

**approval_histories**: id, document_id, actor_id, action(SUBMIT/APPROVE/REJECT/RESUBMIT/WITHDRAW/DELEGATE_FINAL), comment, created_at
**approval_authorities**: id, form_template_id, min_amount, max_amount, final_duty_id, agreement_department_id(NULL)
**attachments**: id, document_id, original_name, stored_path, size, mime, uploaded_at
**notifications**: id, user_id, type, message, link_url, is_read, created_at
**account_codes**: id, code, name, keywords
**scenarios**: id, title, difficulty, description, form_template_id, answer_criteria(JSON), time_limit_min, is_active, sort_order
**scenario_attempts**: id, scenario_id, user_id, document_id, score, result_detail(JSON), started_at, submitted_at
**validation_rules**: id, code, form_template_id(NULL=공통), level(ERROR/WARNING), message, is_active, params(JSON)
**validation_logs**: id, user_id, document_id, rule_code, level, field, created_at

### 5.5 주요 URL / API
| Method | URL | 설명 | 권한 |
|---|---|---|---|
| GET/POST | `/login`, `/logout` | 로그인/로그아웃 | 공개 |
| GET | `/` | 대시보드(역할별) | 로그인 |
| GET | `/documents/new?form=EXPENSE` | 문서 작성 | 로그인 |
| POST | `/documents/save` | 임시저장 | 로그인 |
| POST | `/documents/<id>/submit` | 상신 (검증 포함) | 기안자 |
| GET | `/documents/<id>` | 문서 상세 + 이력 | 결재선 관계자/관리자 |
| POST | `/documents/<id>/approve` | 승인 | 현재 결재자 |
| POST | `/documents/<id>/reject` | 반려 | 현재 결재자 |
| POST | `/documents/<id>/resubmit` | 재상신(복사본 생성) | 기안자 |
| POST | `/documents/<id>/withdraw` | 회수 | 기안자 |
| POST | `/api/documents/validate` | 실시간 검증(JSON) | 로그인 |
| GET | `/api/approval-line/recommend?form=&amount=` | 결재선 추천 | 로그인 |
| GET | `/boxes/<box_type>` | 문서함 | 로그인 |
| GET | `/api/org/tree` | 조직도 트리 JSON | 로그인 |
| GET | `/api/notifications`, `/api/notifications/unread-count` | 알림 | 로그인 |
| POST | `/api/notifications/<id>/read` | 읽음 처리 | 본인 |
| GET | `/scenarios`, `/scenarios/<id>/start` | 시나리오 | TRAINEE |
| * | `/admin/org`, `/admin/positions`, `/admin/authorities` | 조직·권한 관리 | ADMIN |
| * | `/admin/forms`, `/admin/scenarios`, `/admin/rules` | 양식·시나리오·검증규칙 | ADMIN |
| GET | `/admin/documents`, `/admin/histories`, `/admin/dashboard` | 전체 조회·통계 | ADMIN |
| GET | `/admin/review` | 관리자 검토 대기함 (`ADMIN_REVIEW` 문서 목록) | ADMIN |
| POST | `/admin/review/<id>` | 관리자 수기 승인/반려 (op=approve/reject, 반려는 사유 필수) | ADMIN |

### 5.6 핵심 로직
- **상태 전이**는 `approval_service`에서만 수행 (라우트에서 직접 status 변경 금지). 허용되지 않은 전이는 예외 발생.
- **결재 동시성**: 승인/반려 시 `approval_lines.status='PENDING' AND approver_id=현재사용자` 조건으로 UPDATE 후 영향 행 수 확인 → 0이면 "이미 처리된 문서" 안내.
- **자동 결재 봇**: 상신·승인 이벤트 직후 다음 결재자가 가상 사원이면 `bot_service`가 규칙 평가. MVP는 요청 처리 후 즉시(또는 문서 상세 조회 시 지연 시간 경과 확인) 처리하는 동기 방식, 별도 스케줄러 불필요.
- **재상신**: 원문서는 `REJECTED`로 보존, 새 문서(`version+1`, `parent_document_id`=원문서)를 `DRAFT`로 생성하여 수정 후 상신.

---

## 6. 화면 구성 (IA)

```
[공통 헤더] 로고 | 검색 | 🔔알림(배지) | 사용자명(소속/직급) | 로그아웃
[좌측 메뉴 - 교육자]                  [좌측 메뉴 - 관리자]
 ├ 홈(대시보드)                         ├ 관리자 대시보드
 ├ [온보딩]                             ├ [조회·통계]
 │   ├ 온보딩 홈 (매뉴얼+인수인계 탭)   │   ├ 전체 문서함
 │   ├ 계약서 시뮬레이션                │   ├ 검토 대기함(N)
 │   └ 매뉴얼 이해도 퀴즈               │   ├ 결재 이력 · 통계
 ├ 새 문서 작성                         │   ├ 시나리오 · 실습결과
 ├ 내 할 일                             │   ├ 사이클 관리
 ├ [문서함]                             │   └ 매뉴얼 퀴즈 (AI 생성)
 │   ├ 결재 대기(N) / 진행 / 기안       ├ [설정]
 │   └ 완료 / 반려 / 참조 / 임시보관    │   ├ 조직도 관리 / 직급·직책 / 결재 권한
 ├ [실습]                               │   ├ 문서 양식 / 계정과목 / 검증 규칙
 │   ├ 실습 시나리오                    │   └ 계정 관리 / 실습 데이터 초기화
 │   └ 내 실습 결과                     ├ [조직]
 ├ [조직]                               │   └ 조직도
 │   └ 조직도                           └ [알림]
 └ [알림]                                   └ 알림
     └ 알림
```

주요 화면: 로그인, 교육자 홈(대기 문서·알림·진행중 시나리오), 문서 작성(양식+결재선 지정 모달), 문서 상세(본문·결재란·타임라인·승인/반려 버튼), 문서함 목록, 조직도, 시나리오 목록/결과, 관리자 대시보드 및 각 관리 화면.

---

## 7. 개발 일정 (안)

| 단계 | 기간 | 산출물 |
|---|---|---|
| 1. 기반 구축 | 1주 | 프로젝트 구조, DB 모델, 인증/역할, 시드 데이터, 공통 레이아웃 |
| 2. 조직·권한 | 1주 | 조직도/직급/직책/권한 매트릭스 관리, 조직도 트리 |
| 3. 문서 작성 | 1.5주 | 양식 엔진, 품의서·지출결의서·전표, 첨부, 임시저장 |
| 4. 결재 프로세스 | 1.5주 | 상신·승인·반려·재상신·회수, 결재선 추천, 자동 결재 봇, 이력 |
| 5. 문서함·알림 | 1주 | 7종 문서함, 검색, 알림(교육자·관리자) |
| 6. 검증·시나리오 | 1.5주 | 검증 엔진, 시나리오 등록·수행·채점 |
| 7. 관리자·QA | 1.5주 | 대시보드·통계, 테스트, 버그 수정, 사용자 매뉴얼 |
| **합계** | **약 9주** | |

**MVP 마일스톤(4주차 말)**: 로그인 → 지출결의서 작성 → 자동 결재 봇 승인/반려 → 재상신 → 문서함 확인까지 1회 흐름 동작.

---

## 8. 인수 기준 (Acceptance Criteria)

1. 교육자는 지출결의서를 작성하여 상신할 수 있고, 필수값 누락·합계 불일치·결재선 권한 미달 시 상신이 차단되며 오류 위치가 표시된다.
2. 결재자는 결재 대기함에서 문서를 열어 승인/반려할 수 있으며, 반려 시 사유 없이 처리되지 않는다.
3. 반려된 문서는 재상신 시 원문서와 연결되고, 이력 타임라인에 상신→반려→재상신→승인이 순서대로 표시된다.
4. 금액 구간별로 권한 매트릭스에 맞는 결재선이 자동 추천된다.
5. 결재 요청/승인/반려 시 해당 사용자에게 30초 이내 알림 배지가 갱신된다.
6. 관리자는 본인 문서함·결재 이력·업무 알림을 교육자와 동일하게 사용할 수 있고, 추가로 전체 문서·통계를 조회할 수 있다.
7. 교육자는 관리자 URL에 접근할 수 없다(403).
8. 기본 시나리오 6종을 수행하면 항목별 채점 결과가 표시되고, 관리자 대시보드에 반영된다.
9. 혼자 로그인한 교육자도 가상 결재자(봇)를 통해 전 프로세스를 완주할 수 있다.

---

## 9. 리스크 및 확인 사항

| # | 항목 | 내용 / 제안 |
|---|---|---|
| 1 | **역할 용어** | "교육자"를 실습 참여자로 해석함. 강사(교육자)와 실습생을 별도 역할로 나눠야 한다면 `INSTRUCTOR` 역할 추가 필요 |
| 2 | 실제 그룹웨어 유사성 | 특정 상용 그룹웨어의 디자인·명칭을 그대로 복제하지 않고, 일반적인 전자결재 UX 패턴을 따름 |
| 3 | SQLite 동시성 | 교육장 50명 이내 기준 WAL 모드로 충분. 그 이상 확장 시 PostgreSQL 전환 고려(ORM 사용으로 전환 비용 낮음) |
| 4 | 회계 정확성 | 계정과목·증빙 규칙은 교육용 단순화 버전. 사내 회계 담당자 검수 권장 |
| 5 | 문서 양식 범위 | MVP는 품의서·지출결의서·전표 3종, 휴가·출장은 P1 |

---

## 10. 용어 정의

| 용어 | 설명 |
|---|---|
| 기안 | 문서를 작성하여 결재를 요청하는 행위 |
| 상신 | 작성한 문서를 결재선에 올리는 행위 |
| 결재선 | 문서를 검토·승인하는 사람들의 순서 |
| 합의(협조) | 관련 부서의 동의를 받는 결재 유형 |
| 전결 | 위임받은 결재권자가 최종 결재하여 상위 결재를 생략하는 것 |
| 반려 | 결재자가 문서를 승인하지 않고 기안자에게 돌려보내는 것 |
| 재상신 | 반려된 문서를 수정하여 다시 상신하는 것 |
| 회수 | 결재 진행 전 기안자가 문서를 되돌려받는 것 |
| 전표 | 회계 거래를 차변/대변으로 기록한 문서 |
| 품의서 | 업무 집행 전 승인을 받기 위한 문서 |
| 지출결의서 | 비용 지출에 대한 승인을 받기 위한 문서 |

---

## 11. 변경 이력

| 날짜 | 관련 ID | 변경 요약 | 영향 파일 |
|---|---|---|---|
| 2026-12-10 | QUIZ-01 ~ QUIZ-07 | **매뉴얼 이해도 퀴즈 도입**: 관리자가 Claude API로 4지선다 문항 자동 생성 → 교육자가 온보딩 페이지에서 응시 → 자동 채점. API 키 미설정 시 룰 기반 샘플 폴백 | `app/models.py` (QuizSet/Question/Attempt/Answer), `app/services/ai_quiz_service.py` (신규), `app/blueprints/admin.py`·`onboarding.py`, `app/templates/admin/quizzes*.html` (신규 3), `app/templates/onboarding/quiz*.html` (신규 3), `app/templates/base.html`, `app/templates/onboarding/index.html`, `requirements.txt`, `.env.example` |
| 2026-12-10 | ORG-07, ONB-02 등 | 가상 회사명 "샌드박스(주)" → "**이트너스(주)**"로 전면 변경(회사명 참조만 변경, "실습 샌드박스"라는 개념어는 유지) | `seeds/seed_data.py`, `app/templates/{onboarding/index,documents/_body,documents/print,main/org}.html`, DB `companies` 레코드 UPDATE |
| 2026-12-10 | ONB-01 ~ ONB-06 | **신규 섹션 ONB(온보딩) 도입**: `/onboarding` 허브 + 회사 매뉴얼 + 인수인계서 + 시뮬레이션 묶음. 교육자 좌측 사이드바 최상단에 추가. 로직 중복 없이 기존 `/documents/new?form=`·`/scenarios/*`로 진입 | `app/blueprints/onboarding.py` (신규), `app/__init__.py`, `app/templates/onboarding/*` (신규 4개), `app/templates/base.html` |
| 2026-12-10 | CONTRACT-01 ~ CONTRACT-04 | **계약서 양식 3종(근로/NDA/용역) 추가**: `clauses` 필드 타입 신설(필수/선택/독소 뱃지), 전용 검증 VAL-20~26, 채점 기준 `required_clauses`·`no_toxic_clauses`, 상세/인쇄 하단 갑/을 서명란 | `seeds/seed_data.py` (FORMS/AUTHORITIES/VALIDATION_RULES/SCENARIOS), `app/services/doc_service.py` (parse_form_data), `app/services/validation_service.py` (`_validate_contract`), `app/services/scoring_service.py`, `app/templates/documents/editor.html`·`_body.html`, `app/static/css/app.css`, `app/static/js/editor.js` |
| 2026-12-09 | HIST-03 | "교육자별 통계" 표에서 관리자 행 제외(통계 집계 대상을 TRAINEE로 한정). 헤더 "사용자별 통계" → "교육자별 통계", "구분" 열 삭제 | `app/blueprints/admin.py` (histories), `app/templates/admin/histories.html` |
| 2026-12-09 | ADM-03 | 교육자별 진척도 테이블에 `table-hover` + 행 전체 `onclick`으로 결재 이력 이동. 꼬리의 "이력" 링크 열 제거 | `app/templates/admin/dashboard.html` |
| 2026-12-09 | ADM-02 | 오류 TOP 10에 실수자(교육자 ×횟수, 상위 3명 + "외 N명") 및 더미 평균 작업시간(rule_code에서 결정적 산출) 표시 | `app/blueprints/admin.py` (dashboard), `app/templates/admin/dashboard.html` |
| 2026-12-09 | §6 IA | 좌측 사이드바에서 "조직"과 "알림"을 각각 독립 nav-section으로 분리. 관리자 메뉴에서 "조직"을 조회·통계·설정 섹션 아래로 이동 | `app/templates/base.html` |
| 2026-12-09 | APV-08, APV-11, BOX-06, §3.4.2 | 봇/관리자 반려 역할 분리: 봇은 WARNING만 반려, 시나리오 연결 문서는 최종 승인 시 `ADMIN_REVIEW`로 전이 → 관리자가 "검토 대기함"에서 사유 적어 수기 승인/반려 | `app/models.py`, `app/services/approval_service.py`, `app/services/box_service.py`, `app/blueprints/admin.py`, `app/templates/admin/review_queue.html`, `app/templates/documents/detail.html`, `app/templates/base.html`, `app/filters.py` |
| 2026-12-09 | SCN-05 | 사이클·단일 시나리오 카드 UI 통합(공용 매크로), 사이클 단계에 기간 힌트 뱃지 노출, 섹션 제목 "업무 사이클 시나리오"로 정리. 시드 데모 사이클 이름에서 "테스트" 문구 제거 | `app/blueprints/scenarios.py`, `app/templates/scenarios/index.html`, `app/static/css/app.css`, DB(`cycles.name`) |
| 2026-12-09 | ADM-02, ADM-02a | 오류 TOP 10 간소화(교육자 이름·더미 평균시간 제거). 신규 "시나리오별 평균 소요 시간" 바 차트 박스 추가 — `ScenarioAttempt` 기준 실제 집계 | `app/blueprints/admin.py`, `app/templates/admin/dashboard.html`, `app/static/css/app.css` |
| 2026-12-09 | ADM-02a | 소요시간 시각화를 바 차트에서 **strip plot(개별 점 + 평균선)**으로 교체 — 분산/이상치/표본수를 한 그림에 노출 | `app/blueprints/admin.py`, `app/templates/admin/dashboard.html`, `app/static/css/app.css` |
