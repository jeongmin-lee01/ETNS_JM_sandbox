"""초기 데이터: 가상 회사 '이트너스(주)' 조직도, 직급, 양식, 권한, 시나리오, 검증 규칙.

기본 계정 (교육용 테스트 계정 — 운영 환경에서는 반드시 변경)
  관리자 : admin / admin1234
  교육자 : trainee1 ~ trainee3 / test1234
"""
import json

from app.extensions import db
from app.models import (
    AccountCode, ApprovalAuthority, Company, CycleTemplate, Department, Duty, Employee,
    FormTemplate, Position, Scenario, User, ValidationRule,
)

DEFAULT_ADMIN = ("admin", "admin1234")
DEFAULT_TRAINEE_PASSWORD = "test1234"

POSITIONS = ["사원", "주임", "대리", "과장", "차장", "부장", "이사", "상무", "전무", "대표이사"]
DUTIES = [("팀원", 1), ("팀장", 2), ("본부장", 3), ("대표", 4)]

# (본부명, 코드, 본부장 직급, [(팀명, 코드)])
ORG = [
    ("경영지원본부", "MGT", "상무", [("인사팀", "HR"), ("재무팀", "FIN"), ("총무팀", "GA")]),
    ("영업본부", "SAL", "전무", [("영업1팀", "SAL1"), ("영업2팀", "SAL2")]),
    ("기술본부", "TEC", "이사", [("개발팀", "DEV"), ("기획팀", "PLN")]),
]

# 팀 구성: 팀장(부장/차장) + 과장 + 대리 + 주임 + 사원
TEAM_POSITIONS = ["부장", "과장", "대리", "주임", "사원"]

NAMES = [
    "강도윤", "윤서연", "최민준", "정하은", "조현우", "장지아", "임건우", "오수빈",
    "한예준", "신다인", "서지호", "권유나", "황시우", "안채원", "송도현", "류지민",
    "전하준", "홍서윤", "고은우", "문소율", "양태윤", "손아린", "배준서", "백나윤",
    "허지안", "남궁민", "노하람", "심재원", "유가은", "구민서", "곽도경", "성예린",
    "차윤호", "주하린", "우승현", "민서진", "나현서", "진태오", "엄지율", "탁세아",
]

# 교육자/관리자 계정에 매핑될 사원: (팀 코드, 이름, 직급)
ACCOUNT_EMPLOYEES = {
    "trainee1": ("SAL1", "김신입", "사원"),
    "trainee2": ("DEV", "이주니", "사원"),
    "trainee3": ("GA", "박새내", "사원"),
    "admin": ("HR", "한관리", "과장"),
}

ACCOUNT_CODES = [
    ("103", "보통예금", "예금,이체,계좌"),
    ("135", "부가세대급금", "부가세,매입세액"),
    ("212", "비품", "노트북,모니터,PC,컴퓨터,의자,책상,비품,프린터"),
    ("251", "외상매입금", "외상,매입대금"),
    ("811", "복리후생비", "회식,식대,간식,경조,야근,생일,워크숍"),
    ("812", "여비교통비", "택시,KTX,SRT,교통,출장,숙박,항공,주유,버스,호텔"),
    ("813", "접대비", "거래처,접대,선물,고객"),
    ("814", "회의비", "회의,다과,미팅"),
    ("815", "소모품비", "소모품,사무용품,토너,문구,복사용지"),
    ("816", "도서인쇄비", "도서,인쇄,명함,책"),
    ("817", "지급수수료", "수수료,송금"),
    ("821", "교육훈련비", "교육,세미나,강의,연수"),
]

FORMS = [
    {
        "code": "PROPOSAL", "name": "품의서", "type_code": "PRO",
        "description": "업무 집행 전 승인을 받기 위한 문서 (구매, 계약, 행사 등)",
        "requires_attachment": False,
        "schema": {
            "amount": {"field": "amount"},
            "fields": [
                {"name": "purpose", "label": "품의 목적", "type": "textarea", "required": True, "rows": 2},
                {"name": "body", "label": "품의 내용", "type": "textarea", "required": True, "rows": 6,
                 "placeholder": "배경, 세부 내역, 기대 효과 등을 작성하세요."},
                {"name": "amount", "label": "예상 금액(원)", "type": "number", "required": True},
                {"name": "exec_date", "label": "시행 예정일", "type": "date", "required": True, "future_ok": True},
            ],
        },
    },
    {
        "code": "EXPENSE", "name": "지출결의서", "type_code": "EXP",
        "description": "비용 지출에 대한 승인을 받기 위한 문서 (증빙 첨부 필수)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "total"},
            "fields": [
                {"name": "expense_date", "label": "지출일", "type": "date", "required": True},
                {"name": "payment_method", "label": "결제수단", "type": "select", "required": True,
                 "options": ["법인카드", "계좌이체", "현금"]},
                {"name": "evidence_type", "label": "증빙 유형", "type": "select", "required": True,
                 "options": ["세금계산서", "카드영수증", "현금영수증", "간이영수증", "증빙없음"]},
                {"name": "ref_document", "label": "관련 품의서", "type": "ref_document", "ref_form": "PROPOSAL"},
                {"name": "items", "label": "지출 내역", "type": "table", "required": True,
                 "columns": [
                     {"name": "description", "label": "적요", "type": "text", "required": True},
                     {"name": "account", "label": "계정과목", "type": "account", "required": True},
                     {"name": "supply", "label": "공급가액", "type": "number", "required": True},
                     {"name": "vat", "label": "부가세", "type": "number"},
                     {"name": "vendor", "label": "거래처", "type": "text"},
                 ]},
                {"name": "total", "label": "총 지출금액(원)", "type": "number", "required": True,
                 "help": "지출 내역의 공급가액+부가세 합계와 일치해야 합니다."},
                {"name": "note", "label": "비고 (참석자·목적 등)", "type": "textarea", "rows": 2},
            ],
        },
    },
    {
        "code": "VOUCHER", "name": "일반전표", "type_code": "VOU",
        "description": "회계 거래를 차변/대변으로 기록하는 문서",
        "requires_attachment": False,
        "schema": {
            "amount": {"table": "lines", "column": "amount", "where": {"side": "차변"}},
            "fields": [
                {"name": "voucher_date", "label": "전표일자", "type": "date", "required": True},
                {"name": "summary", "label": "전표 적요", "type": "text", "required": True},
                {"name": "ref_document", "label": "관련 지출결의서", "type": "ref_document", "ref_form": "EXPENSE"},
                {"name": "lines", "label": "분개 내역", "type": "table", "required": True,
                 "columns": [
                     {"name": "side", "label": "차/대", "type": "select", "required": True, "options": ["차변", "대변"]},
                     {"name": "account", "label": "계정과목", "type": "account", "required": True},
                     {"name": "amount", "label": "금액", "type": "number", "required": True},
                     {"name": "memo", "label": "적요", "type": "text"},
                 ]},
            ],
        },
    },
    # ---- EXT-01: HR 문서군 (복리후생 영역) -------------------------------
    {
        "code": "CONDOLENCE", "name": "경조금 신청서", "type_code": "CND",
        "description": "경조사 발생 시 회사 지원금을 신청하는 문서 (증빙 첨부 필수)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "amount"},
            "fields": [
                {"name": "event_type", "label": "경조 유형", "type": "select", "required": True,
                 "options": ["결혼", "출산", "장례", "회갑", "기타"]},
                {"name": "event_date", "label": "경조일", "type": "date", "required": True},
                {"name": "relation", "label": "대상자 관계", "type": "select", "required": True,
                 "options": ["본인", "배우자", "자녀", "부모", "조부모", "형제자매", "기타"]},
                {"name": "target_name", "label": "대상자 이름", "type": "text", "required": True},
                {"name": "amount", "label": "신청 금액(원)", "type": "number", "required": True,
                 "help": "회사 경조 규정에 따른 지원 금액을 입력하세요."},
                {"name": "note", "label": "비고", "type": "textarea", "rows": 2},
            ],
        },
    },
    {
        "code": "MEDICAL", "name": "의료비 청구서", "type_code": "MED",
        "description": "임직원 본인 또는 가족 의료비 지원 신청서 (영수증·진료내역서 첨부)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "total"},
            "fields": [
                {"name": "treat_date", "label": "진료일", "type": "date", "required": True},
                {"name": "patient", "label": "환자명", "type": "text", "required": True},
                {"name": "relation", "label": "관계", "type": "select", "required": True,
                 "options": ["본인", "배우자", "자녀", "부모"]},
                {"name": "hospital", "label": "병원명", "type": "text", "required": True},
                {"name": "treat_kind", "label": "진료 구분", "type": "select", "required": True,
                 "options": ["외래", "입원", "약제", "건강검진", "기타"]},
                {"name": "total", "label": "청구 금액(원)", "type": "number", "required": True},
                {"name": "note", "label": "비고 (상세 내역)", "type": "textarea", "rows": 2},
            ],
        },
    },
    {
        "code": "TUITION", "name": "학자금 신청서", "type_code": "TUI",
        "description": "임직원 본인 또는 자녀 학자금 지원 신청서 (재학증명서·납입증명서 첨부)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "amount"},
            "fields": [
                {"name": "semester", "label": "학기", "type": "select", "required": True,
                 "options": ["2026년 1학기", "2026년 2학기", "2027년 1학기", "2027년 2학기"]},
                {"name": "student", "label": "학생명", "type": "text", "required": True},
                {"name": "relation", "label": "관계", "type": "select", "required": True,
                 "options": ["본인", "자녀"]},
                {"name": "school_level", "label": "학교 구분", "type": "select", "required": True,
                 "options": ["초등학교", "중학교", "고등학교", "대학교", "대학원"]},
                {"name": "school", "label": "학교명", "type": "text", "required": True},
                {"name": "amount", "label": "납입금액(원)", "type": "number", "required": True},
                {"name": "note", "label": "비고", "type": "textarea", "rows": 2},
            ],
        },
    },
    # ---- CONTRACT-01: 회사 계약서 종합 실습 ----------------------------
    # 공통 설계 메모:
    #  · 당사자(갑/을) 정보는 각 양식 상단에 공통으로 배치
    #  · 핵심 조항은 신규 field type "clauses" 로 조합(필수/선택/독소 뱃지)
    #  · 결재선은 기존 매트릭스 사용(법무 합의: 총무팀=GA)
    {
        "code": "EMPLOYMENT", "name": "근로계약서", "type_code": "EMP",
        "description": "신규 입사자와 체결하는 근로계약서 (주민번호·근로조건 확인서 등 증빙 첨부)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "annual_salary"},
            "fields": [
                {"name": "party_b_name", "label": "근로자(을) 성명", "type": "text", "required": True},
                {"name": "party_b_birth", "label": "근로자 생년월일", "type": "date", "required": True,
                 "future_ok": True},
                {"name": "party_b_address", "label": "근로자 주소", "type": "text", "required": True},
                {"name": "position_title", "label": "직무 / 직위", "type": "text", "required": True,
                 "placeholder": "예: 백엔드 개발자 / 사원"},
                {"name": "contract_type", "label": "계약 형태", "type": "select", "required": True,
                 "options": ["기간의 정함 없음(정규직)", "기간의 정함 있음(계약직)"]},
                {"name": "start_date", "label": "근로개시일", "type": "date", "required": True,
                 "future_ok": True},
                {"name": "end_date", "label": "계약종료일 (계약직만)", "type": "date", "future_ok": True,
                 "help": "정규직은 비워두세요."},
                {"name": "probation_months", "label": "수습기간(개월)", "type": "number",
                 "help": "근로기준법상 최대 3개월 권장. 수습 없을 경우 0 입력."},
                {"name": "work_place", "label": "근무 장소", "type": "text", "required": True,
                 "placeholder": "예: 서울특별시 강남구 본사 사무실"},
                {"name": "work_hours", "label": "근로시간 / 휴게", "type": "textarea", "required": True,
                 "rows": 2, "placeholder": "예: 09:00~18:00 (휴게 12:00~13:00), 주 40시간"},
                {"name": "annual_salary", "label": "연봉(원)", "type": "number", "required": True,
                 "help": "2026년 최저임금 월 환산(약 209만원) 기준으로 연 2,520만원 이상을 권장합니다."},
                {"name": "clauses", "label": "계약 조항 선택", "type": "clauses", "required": True,
                 "help": "필수 조항은 반드시 포함해야 하며, 독소 조항 선택 시 경고가 표시됩니다.",
                 "options": [
                     {"code": "term", "label": "제1조 근로계약기간", "kind": "required"},
                     {"code": "duty", "label": "제2조 근무장소 및 담당업무", "kind": "required"},
                     {"code": "hours", "label": "제3조 근로시간 및 휴게", "kind": "required"},
                     {"code": "wage", "label": "제4조 임금의 구성·계산·지급", "kind": "required"},
                     {"code": "holiday", "label": "제5조 휴일 및 휴가", "kind": "required"},
                     {"code": "insurance", "label": "제6조 사회보험 가입", "kind": "required"},
                     {"code": "severance", "label": "제7조 퇴직금", "kind": "required"},
                     {"code": "overtime_pay", "label": "연장·야간·휴일근로 가산수당", "kind": "optional"},
                     {"code": "welfare", "label": "복리후생 (중식·교통비 지원 등)", "kind": "optional"},
                     {"code": "education", "label": "교육훈련 및 자기계발비 지원", "kind": "optional"},
                     {"code": "noncompete3y", "label": "퇴사 후 3년 경업금지(위약벌 1억원)", "kind": "toxic",
                      "warn": "경업금지는 통상 1년 이내, 보상 대가 없는 위약벌은 무효 소지가 큽니다."},
                     {"code": "wage_cut", "label": "회사 사정 악화 시 급여 삭감·미지급 가능", "kind": "toxic",
                      "warn": "일방적 임금 삭감 조항은 근로기준법 위반입니다."},
                     {"code": "ip_personal", "label": "근무 중 개인 시간 저작물도 회사 귀속", "kind": "toxic",
                      "warn": "직무와 무관한 개인 저작물까지 포함하면 저작권법상 다툼 소지가 큽니다."},
                 ]},
                {"name": "special_terms", "label": "특약사항", "type": "textarea", "rows": 2},
            ],
        },
    },
    {
        "code": "NDA", "name": "비밀유지계약서(NDA)", "type_code": "NDA",
        "description": "외부 업체·개인과 체결하는 비밀유지계약서 (사업자등록증 등 첨부)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "penalty_amount"},
            "fields": [
                {"name": "party_b_name", "label": "상대방(을) 상호/성명", "type": "text", "required": True},
                {"name": "party_b_regno", "label": "상대방 사업자번호/주민번호", "type": "text", "required": True,
                 "placeholder": "예: 123-45-67890"},
                {"name": "party_b_address", "label": "상대방 주소", "type": "text", "required": True},
                {"name": "purpose", "label": "계약 목적", "type": "textarea", "required": True, "rows": 2,
                 "placeholder": "예: OO 프로젝트 수행을 위한 기술자료 공유"},
                {"name": "scope", "label": "비밀정보의 범위", "type": "textarea", "required": True, "rows": 3,
                 "placeholder": "예: 설계도, 소스코드, 고객 명단, 가격 정보 등"},
                {"name": "contract_date", "label": "계약 체결일", "type": "date", "required": True,
                 "future_ok": True},
                {"name": "term_months", "label": "비밀유지 유효기간(개월)", "type": "number", "required": True,
                 "help": "통상 24~60개월. 60개월 초과 시 경고가 발생합니다."},
                {"name": "penalty_amount", "label": "위약금(원)", "type": "number",
                 "help": "위약금이 없다면 0 입력. 과도한 위약금은 무효 소지."},
                {"name": "clauses", "label": "계약 조항 선택", "type": "clauses", "required": True,
                 "options": [
                     {"code": "nda_def", "label": "제1조 비밀정보의 정의", "kind": "required"},
                     {"code": "nda_obl", "label": "제2조 비밀유지 의무", "kind": "required"},
                     {"code": "nda_use", "label": "제3조 사용 제한(목적 외 사용 금지)", "kind": "required"},
                     {"code": "nda_return", "label": "제4조 계약 종료 시 자료 반환·파기", "kind": "required"},
                     {"code": "nda_term", "label": "제5조 유효기간", "kind": "required"},
                     {"code": "nda_exception", "label": "제6조 예외사항(공지 정보·독자 개발 등)", "kind": "required"},
                     {"code": "nda_gov", "label": "분쟁 시 준거법·관할법원", "kind": "optional"},
                     {"code": "nda_audit", "label": "비밀정보 관리 상태 감사권", "kind": "optional"},
                     {"code": "nda_perpetual", "label": "비밀유지 의무 영구 지속", "kind": "toxic",
                      "warn": "영구 비밀유지는 통상 무효. 5년 이내가 적정."},
                     {"code": "nda_unlimited", "label": "위약벌 무한 책임(상한 없음)", "kind": "toxic",
                      "warn": "손해액 상한 없는 위약벌은 분쟁 소지가 큽니다."},
                 ]},
                {"name": "special_terms", "label": "특약사항", "type": "textarea", "rows": 2},
            ],
        },
    },
    {
        "code": "SERVICE", "name": "용역계약서", "type_code": "SVC",
        "description": "외주 용역/도급 계약서 (견적서·사업자등록증 첨부)",
        "requires_attachment": True,
        "schema": {
            "amount": {"field": "contract_amount"},
            "fields": [
                {"name": "party_b_name", "label": "수급인(을) 상호", "type": "text", "required": True},
                {"name": "party_b_regno", "label": "수급인 사업자번호", "type": "text", "required": True},
                {"name": "party_b_address", "label": "수급인 주소", "type": "text", "required": True},
                {"name": "project_name", "label": "용역명", "type": "text", "required": True,
                 "placeholder": "예: 코퍼레이트 홈페이지 리뉴얼 디자인"},
                {"name": "scope_of_work", "label": "용역 범위", "type": "textarea", "required": True, "rows": 3,
                 "placeholder": "예: 메인·서브 페이지 디자인, 반응형, 최대 3회 수정"},
                {"name": "deliverables", "label": "산출물", "type": "textarea", "required": True, "rows": 2,
                 "placeholder": "예: Figma 원본 파일, 이미지 리소스 ZIP"},
                {"name": "period_start", "label": "용역 시작일", "type": "date", "required": True,
                 "future_ok": True},
                {"name": "period_end", "label": "용역 종료일", "type": "date", "required": True,
                 "future_ok": True},
                {"name": "contract_amount", "label": "계약 금액(원, VAT 포함)", "type": "number", "required": True},
                {"name": "payment_terms", "label": "지급 조건", "type": "select", "required": True,
                 "options": ["계약금 50% / 잔금 50%", "선금 30% / 중도금 30% / 잔금 40%",
                             "용역 완료 후 일시 지급", "월정액"]},
                {"name": "clauses", "label": "계약 조항 선택", "type": "clauses", "required": True,
                 "options": [
                     {"code": "svc_scope", "label": "제1조 용역의 범위와 산출물", "kind": "required"},
                     {"code": "svc_period", "label": "제2조 용역 수행 기간", "kind": "required"},
                     {"code": "svc_price", "label": "제3조 대금 및 지급 조건", "kind": "required"},
                     {"code": "svc_quality", "label": "제4조 검수 및 하자 보수", "kind": "required"},
                     {"code": "svc_ip", "label": "제5조 산출물 지식재산권 귀속", "kind": "required"},
                     {"code": "svc_conf", "label": "제6조 비밀유지", "kind": "required"},
                     {"code": "svc_change", "label": "변경 및 추가 작업 정산 기준", "kind": "optional"},
                     {"code": "svc_subcontract", "label": "재위탁 금지 또는 사전승인", "kind": "optional"},
                     {"code": "svc_delay", "label": "지연배상금 (일 0.1% / 계약금액의 10% 상한)", "kind": "optional"},
                     {"code": "svc_unlimited_rev", "label": "횟수 제한 없는 무제한 수정 요구", "kind": "toxic",
                      "warn": "무제한 수정 조항은 수급인에게 과도한 부담. 분쟁의 주요 원인."},
                     {"code": "svc_no_ip_split", "label": "기존 저작물 포함 모든 IP 발주사 귀속", "kind": "toxic",
                      "warn": "수급인 사전 저작물까지 포함하면 저작권법 위반 소지."},
                 ]},
                {"name": "special_terms", "label": "특약사항", "type": "textarea", "rows": 2},
            ],
        },
    },
]

# (양식, 최소, 최대(미만), 최종결재 직책, 합의부서코드)
AUTHORITIES = [
    ("EXPENSE", 0, 1_000_000, "팀장", None),
    ("EXPENSE", 1_000_000, 10_000_000, "본부장", None),
    ("EXPENSE", 10_000_000, None, "대표", "FIN"),
    ("PROPOSAL", 0, 5_000_000, "팀장", None),
    ("PROPOSAL", 5_000_000, 30_000_000, "본부장", "FIN"),
    ("PROPOSAL", 30_000_000, None, "대표", "FIN"),
    ("VOUCHER", 0, 5_000_000, "팀장", "FIN"),
    ("VOUCHER", 5_000_000, 50_000_000, "본부장", "FIN"),
    ("VOUCHER", 50_000_000, None, "대표", "FIN"),
    # EXT-01: HR 문서군 결재 권한 (인사팀 합의)
    ("CONDOLENCE", 0, None, "팀장", "HR"),
    ("MEDICAL", 0, 500_000, "팀장", "HR"),
    ("MEDICAL", 500_000, None, "본부장", "HR"),
    ("TUITION", 0, 2_000_000, "팀장", "HR"),
    ("TUITION", 2_000_000, None, "본부장", "HR"),
    # CONTRACT-01: 계약서 결재 권한 — 법무 역할은 총무팀(GA)이 수행
    ("EMPLOYMENT", 0, None, "본부장", "HR"),       # 근로계약은 본부장 결재 + 인사팀 합의
    ("NDA", 0, None, "팀장", "GA"),                # NDA는 팀장 전결 + 총무(법무) 합의
    ("SERVICE", 0, 10_000_000, "팀장", "GA"),      # 소액 용역은 팀장 + 총무 합의
    ("SERVICE", 10_000_000, 50_000_000, "본부장", "GA"),
    ("SERVICE", 50_000_000, None, "대표", "GA"),
]

VALIDATION_RULES = [
    ("VAL-01", "필수 항목 누락", "ERROR", "필수 항목을 입력하세요."),
    ("VAL-02", "지출 합계 불일치", "ERROR", "지출 내역 합계와 총 지출금액이 일치하지 않습니다."),
    ("VAL-03", "차대 불일치", "ERROR", "차변 합계와 대변 합계가 일치하지 않습니다."),
    ("VAL-04", "결재 권한 미달", "ERROR", "금액에 맞는 최종 결재권자가 결재선에 없습니다."),
    ("VAL-05", "결재선 순서 오류", "ERROR", "결재선은 하위 직급에서 상위 직급 순으로 지정해야 합니다."),
    ("VAL-06", "본인 결재 지정", "ERROR", "기안자 본인을 결재자로 지정할 수 없습니다."),
    ("VAL-07", "증빙 부적정", "WARNING", "3만원 초과 지출은 적격증빙(세금계산서·카드영수증·현금영수증)이 필요합니다."),
    ("VAL-08", "계정과목 불일치 의심", "WARNING", "적요 내용과 계정과목이 맞지 않는 것 같습니다."),
    ("VAL-09", "날짜 범위 이상", "WARNING", "날짜가 미래이거나 90일 이상 지난 날짜입니다."),
    ("VAL-10", "품의 금액 초과", "WARNING", "연결된 품의서 금액을 초과했습니다."),
    ("VAL-11", "부가세 계산 오류", "WARNING", "부가세는 공급가액의 10%여야 합니다."),
    ("VAL-12", "첨부파일 누락", "ERROR", "증빙 첨부파일이 필요한 문서입니다."),
    ("VAL-13", "합의 부서 누락", "ERROR", "해당 금액은 지정 부서의 합의가 필요합니다."),
    # CONTRACT-01: 계약서 전용 검증
    ("VAL-20", "필수 계약조항 누락", "ERROR", "계약서에 필수 조항이 모두 포함되어야 합니다."),
    ("VAL-21", "독소 조항 포함", "WARNING", "법률상 분쟁 소지가 있는 조항이 포함되어 있습니다."),
    ("VAL-22", "최저임금 미달", "ERROR", "연봉이 최저임금(월 2,096,270원, 연 2,515,524원) 미만입니다."),
    ("VAL-23", "수습기간 과다", "WARNING", "수습기간은 근로기준법상 통상 3개월 이내가 적정합니다."),
    ("VAL-24", "NDA 유효기간 과다", "WARNING", "비밀유지 유효기간은 통상 60개월(5년) 이내가 적정합니다."),
    ("VAL-25", "계약기간 역순", "ERROR", "종료일이 시작일보다 앞설 수 없습니다."),
    ("VAL-26", "계약직 종료일 누락", "ERROR", "계약직은 계약종료일을 반드시 입력해야 합니다."),
]

CYCLE_TEMPLATES = [
    {
        "code": "MONTHLY_PAYROLL",
        "name": "월간 급여 사이클",
        "description": (
            "4대보험 관리 → 예수금 대장 → 급여 작업 → 원천세 신고 순서의 월 단위 업무 흐름을 "
            "실습하기 위한 사이클 템플릿입니다. 각 단계의 금액·대상 부서 등 구체적인 값은 "
            "관리자가 교육 상황에 맞게 수정하세요."
        ),
        "steps": [
            {"order": 1, "day_hint": "15일 전", "title": "4대보험 자격 신고 품의",
             "form_code": "PROPOSAL", "difficulty": "초급",
             "description_template": (
                 "이번 달 입/퇴사자의 4대보험 자격 변동 사항을 정리해 공단에 신고하는 품의서를 올리세요. "
                 "(인원·금액 등 구체 수치는 관리자가 수정)"
             ),
             "learning_points": "자격 취득/상실 구분, 공단 신고 마감일(15일) 인식",
             "criteria": {"title_keywords": ["4대보험"]}},
            {"order": 2, "day_hint": "16~19일", "title": "예수금 대장 작성 품의",
             "form_code": "PROPOSAL", "difficulty": "초급",
             "description_template": (
                 "4대보험 고지 내역을 확인하고 예수금 대장을 작성·보고하는 품의를 올리세요."
             ),
             "learning_points": "예수금 개념, 고지 내역 검증",
             "criteria": {"title_keywords": ["예수금"]}},
            {"order": 3, "day_hint": "25일", "title": "급여 지급 지출결의",
             "form_code": "EXPENSE", "difficulty": "중급",
             "description_template": (
                 "이번 달 급여 이체 내역을 지출결의서로 올리세요. 계좌이체·세금계산서 증빙 기준에 유의."
             ),
             "learning_points": "급여 계정 처리, 이체 리스트 확정",
             "criteria": {"field_equals": {"payment_method": "계좌이체"}}},
            {"order": 4, "day_hint": "익월 10일", "title": "원천세 신고 품의",
             "form_code": "PROPOSAL", "difficulty": "중급",
             "description_template": (
                 "지난 달 지급분에 대한 원천세를 홈택스로 신고·납부하는 품의를 올리세요."
             ),
             "learning_points": "원천세 신고마감(10일), 홈택스/위택스 구분",
             "criteria": {"title_keywords": ["원천세"]}},
        ],
    },
]


SCENARIOS = [
    {
        "title": "영업1팀 회식비 정산", "difficulty": "초급", "form": "EXPENSE",
        "description": (
            "12월 4일(금) 영업1팀 분기 마감 회식을 진행했습니다.\n"
            "- 장소: 한우마을 강남점\n- 결제: 법인카드, 총 350,000원 (공급가액 318,182원 / 부가세 31,818원)\n"
            "- 카드 영수증을 받아 두었습니다.\n\n"
            "회식비 지출결의서를 작성하여 상신하세요. 카드영수증 이미지를 첨부해야 합니다."
        ),
        "learning_points": "복리후생비 계정, 카드영수증 증빙, 100만원 미만 팀장 전결",
        "criteria": {
            "title_keywords": ["회식"], "total_amount": 350000,
            "account_names": ["복리후생비"],
            "field_equals": {"payment_method": "법인카드", "evidence_type": "카드영수증"},
            "attachment_required": True, "final_duty": "팀장",
        },
    },
    {
        "title": "거래처 접대 식사비", "difficulty": "초급", "form": "EXPENSE",
        "description": (
            "신규 거래처 (주)한빛유통 구매팀장과 계약 논의를 위한 저녁 식사를 했습니다.\n"
            "- 참석자: 당사 2명(본인, 팀장), 거래처 2명\n- 법인카드 결제 520,000원 (공급가액 472,727원 / 부가세 47,273원)\n\n"
            "접대비 지출결의서를 작성하세요. 비고란에 참석자와 접대 목적을 반드시 기재해야 합니다."
        ),
        "learning_points": "접대비 계정, 참석자·목적 기재, 금액 구간별 결재선",
        "criteria": {
            "total_amount": 520000, "account_names": ["접대비"],
            "field_equals": {"evidence_type": "카드영수증"},
            "fields_nonempty": ["note"], "attachment_required": True, "final_duty": "팀장",
        },
    },
    {
        "title": "신규 입사자 노트북 구매 품의", "difficulty": "중급", "form": "PROPOSAL",
        "description": (
            "다음 달 신규 입사자 5명이 합류합니다. 업무용 노트북 5대 구매 품의를 올려야 합니다.\n"
            "- 견적: 대당 1,500,000원 x 5대 = 7,500,000원 (VAT 포함)\n- 시행 예정일: 2026-12-20\n\n"
            "500만원 이상 품의는 본부장 결재와 재무팀 합의가 필요합니다. 견적서를 첨부하세요."
        ),
        "learning_points": "견적서 첨부, 본부장 결재, 재무팀 합의",
        "criteria": {
            "title_keywords": ["노트북"], "total_amount": 7500000,
            "attachment_required": True, "final_duty": "본부장", "agreement_department": "재무팀",
        },
    },
    {
        "title": "노트북 구매대금 지출결의 (품의 연결)", "difficulty": "중급", "form": "EXPENSE",
        "description": (
            "시나리오 3의 노트북 구매 품의가 승인되어 납품을 받았습니다.\n"
            "- 공급사: (주)테크원, 세금계산서 수취\n- 공급가액 6,818,182원 / 부가세 681,818원 / 합계 7,500,000원\n"
            "- 계좌이체로 지급 예정\n\n"
            "승인된 품의서를 '관련 품의서'로 연결하여 지출결의서를 작성하세요."
        ),
        "learning_points": "품의서 연결, 세금계산서 증빙, 비품 계정, 100만원 이상 본부장 결재",
        "criteria": {
            "total_amount": 7500000, "account_names": ["비품"],
            "field_equals": {"payment_method": "계좌이체", "evidence_type": "세금계산서"},
            "ref_document_required": True, "attachment_required": True, "final_duty": "본부장",
        },
    },
    {
        "title": "부산 출장비 정산", "difficulty": "초급", "form": "EXPENSE",
        "description": (
            "부산 고객사 방문 출장(1박 2일) 경비를 정산합니다. 모두 법인카드로 결제했습니다.\n"
            "- KTX 왕복: 119,600원\n- 숙박(1박): 180,000원\n- 택시: 25,400원\n"
            "(부가세는 별도 구분하지 않고 공급가액에 전액 기재)\n\n"
            "항목별로 지출 내역을 나누어 입력하세요."
        ),
        "learning_points": "여비교통비 계정, 항목별 분리 입력, 증빙 첨부",
        "criteria": {
            "total_amount": 325000, "account_names": ["여비교통비"],
            "field_equals": {"evidence_type": "카드영수증"},
            "min_items": 3, "attachment_required": True, "final_duty": "팀장",
        },
    },
    {
        "title": "반려 대응: 사무용품 구매", "difficulty": "중급", "form": "EXPENSE",
        "description": (
            "급하게 사무용품(복사용지, 토너)을 현금 48,000원에 구매하고 간이영수증을 받았습니다.\n\n"
            "1) 먼저 증빙 유형을 '간이영수증'으로 하여 상신해 보세요.\n"
            "2) 결재자가 반려하면 반려 사유를 확인하세요.\n"
            "3) 판매처에서 현금영수증을 재발급받았다고 가정하고, 증빙을 수정하여 재상신하세요."
        ),
        "learning_points": "적격증빙 기준(3만원 초과), 반려 사유 확인, 재상신",
        "criteria": {
            "total_amount": 48000, "account_names": ["소모품비"],
            "field_equals": {"evidence_type": ["현금영수증", "카드영수증"]},
            "min_version": 2, "attachment_required": True,
        },
    },
    {
        "title": "노트북 구매대금 지급 전표", "difficulty": "고급", "form": "VOUCHER",
        "description": (
            "노트북 구매대금 7,500,000원을 보통예금에서 이체했습니다. 일반전표를 작성하세요.\n"
            "- 차변: 비품 6,818,182원 / 부가세대급금 681,818원\n- 대변: 보통예금 7,500,000원\n\n"
            "차변과 대변 합계가 일치해야 하며, 전표는 재무팀 합의가 필요합니다."
        ),
        "learning_points": "복식부기, 차대 일치, 재무팀 합의",
        "criteria": {
            "total_amount": 7500000, "account_names": ["비품", "부가세대급금", "보통예금"],
            "debit_credit_balanced": True, "final_duty": "본부장", "agreement_department": "재무팀",
        },
    },
    # ---- CONTRACT-01: 계약서 작성 시나리오 --------------------------------
    {
        "title": "신규 백엔드 개발자 근로계약 체결", "difficulty": "중급", "form": "EMPLOYMENT",
        "description": (
            "다음 달 1일자로 입사하는 백엔드 개발자와 근로계약을 체결합니다.\n"
            "- 성명: 조은결 (1998년생)\n- 직무: 백엔드 개발자 / 사원\n- 근무지: 서울특별시 강남구 본사\n"
            "- 연봉: 42,000,000원 (수습 3개월 포함)\n- 정규직\n\n"
            "근로계약서를 작성하여 상신하세요. 근로기준법상 필수 조항 7개를 모두 포함해야 하며, "
            "독소 조항을 선택하면 경고가 발생합니다. 인사팀 합의가 필요합니다."
        ),
        "learning_points": "근로기준법 필수조항, 최저임금·수습기간 검증, 독소조항 식별",
        "criteria": {
            "title_keywords": ["근로계약"], "total_amount": 42000000,
            "field_equals": {"contract_type": "기간의 정함 없음(정규직)"},
            "required_clauses": ["term", "duty", "hours", "wage", "holiday", "insurance", "severance"],
            "no_toxic_clauses": True, "attachment_required": True,
            "final_duty": "본부장", "agreement_department": "인사팀",
        },
    },
    {
        "title": "외주 디자인업체 NDA 체결", "difficulty": "초급", "form": "NDA",
        "description": (
            "홈페이지 리뉴얼 프로젝트에 참여할 디자인 업체와 비밀유지계약을 체결합니다.\n"
            "- 상대방: (주)브랜드랩 (123-45-67890)\n- 소재지: 서울특별시 마포구 상암동\n"
            "- 목적: 홈페이지 리뉴얼 프로젝트 자료 공유\n- 유효기간: 36개월\n\n"
            "NDA는 통상 5년 이내로 유효기간을 설정하고, 영구 비밀유지·무한 위약벌 등 "
            "독소 조항을 피하세요. 법무를 담당하는 총무팀 합의가 필요합니다."
        ),
        "learning_points": "NDA 필수 6개 조항, 유효기간 산정(5년 이내), 영구 비밀유지·무한 위약벌 회피",
        "criteria": {
            "title_keywords": ["NDA", "비밀유지"],
            "required_clauses": ["nda_def", "nda_obl", "nda_use", "nda_return", "nda_term", "nda_exception"],
            "no_toxic_clauses": True, "attachment_required": True,
            "final_duty": "팀장", "agreement_department": "총무팀",
        },
    },
    {
        "title": "홈페이지 디자인 용역계약 (2,500만원)", "difficulty": "고급", "form": "SERVICE",
        "description": (
            "(주)브랜드랩과 체결한 NDA가 승인된 후, 실제 용역계약서를 작성합니다.\n"
            "- 수급인: (주)브랜드랩 (123-45-67890)\n- 용역명: 코퍼레이트 홈페이지 리뉴얼 디자인\n"
            "- 기간: 2027-01-01 ~ 2027-03-31\n- 계약금액: 25,000,000원 (VAT 포함)\n"
            "- 지급: 선금 30% / 중도금 30% / 잔금 40%\n\n"
            "1,000만원 이상 용역은 본부장 결재와 총무팀(법무) 합의가 필요합니다. "
            "'무제한 수정' 같은 독소 조항은 수급인에게 과도한 부담이니 피하세요."
        ),
        "learning_points": "용역계약 필수 6개 조항, 지식재산권 귀속, 무제한 수정·IP 독소조항 회피",
        "criteria": {
            "title_keywords": ["용역"], "total_amount": 25000000,
            "field_equals": {"payment_terms": "선금 30% / 중도금 30% / 잔금 40%"},
            "required_clauses": ["svc_scope", "svc_period", "svc_price", "svc_quality", "svc_ip", "svc_conf"],
            "no_toxic_clauses": True, "attachment_required": True,
            "final_duty": "본부장", "agreement_department": "총무팀",
        },
    },
]


def seed_all():
    if Company.query.first():
        return

    company = Company(name="이트너스(주)")
    db.session.add(company)

    positions = {}
    for i, name in enumerate(POSITIONS, start=1):
        positions[name] = Position(name=name, rank=i)
        db.session.add(positions[name])
    duties = {}
    for name, level in DUTIES:
        duties[name] = Duty(name=name, level=level)
        db.session.add(duties[name])
    db.session.flush()

    names = iter(NAMES)
    ceo_dept = Department(company_id=company.id, name="대표이사실", code="CEO", sort_order=0)
    db.session.add(ceo_dept)
    db.session.flush()
    db.session.add(Employee(name=next(names), department=ceo_dept, position=positions["대표이사"],
                            duty=duties["대표"], bot_rule=json.dumps({"mode": "strict"})))

    departments = {"CEO": ceo_dept}
    account_targets = {code: (key, name, pos) for key, (code, name, pos) in ACCOUNT_EMPLOYEES.items()}
    account_employees = {}

    for hq_order, (hq_name, hq_code, hq_pos, teams) in enumerate(ORG, start=1):
        hq = Department(company_id=company.id, parent=ceo_dept, name=hq_name, code=hq_code, sort_order=hq_order)
        db.session.add(hq)
        departments[hq_code] = hq
        db.session.add(Employee(name=next(names), department=hq, position=positions[hq_pos],
                                duty=duties["본부장"], bot_rule=json.dumps({"mode": "strict"})))
        for t_order, (team_name, team_code) in enumerate(teams, start=1):
            team = Department(company_id=company.id, parent=hq, name=team_name, code=team_code, sort_order=t_order)
            db.session.add(team)
            departments[team_code] = team
            for idx, pos in enumerate(TEAM_POSITIONS):
                is_leader = idx == 0
                db.session.add(Employee(
                    name=next(names), department=team,
                    position=positions["부장" if is_leader else pos],
                    duty=duties["팀장" if is_leader else "팀원"],
                    bot_rule=json.dumps({"mode": "strict" if is_leader else "lenient"}),
                ))
            if team_code in account_targets:
                key, emp_name, pos = account_targets[team_code]
                emp = Employee(name=emp_name, department=team, position=positions[pos],
                               duty=duties["팀원"], bot_rule=json.dumps({"mode": "lenient"}))
                db.session.add(emp)
                account_employees[key] = emp
    db.session.flush()

    # 계정
    admin_user = User(username=DEFAULT_ADMIN[0], role=User.ROLE_ADMIN, employee=account_employees["admin"])
    admin_user.set_password(DEFAULT_ADMIN[1])
    db.session.add(admin_user)
    for key in ("trainee1", "trainee2", "trainee3"):
        u = User(username=key, role=User.ROLE_TRAINEE, employee=account_employees[key])
        u.set_password(DEFAULT_TRAINEE_PASSWORD)
        db.session.add(u)

    for code, name, kw in ACCOUNT_CODES:
        db.session.add(AccountCode(code=code, name=name, keywords=kw))

    forms = {}
    for f in FORMS:
        forms[f["code"]] = FormTemplate(
            code=f["code"], name=f["name"], type_code=f["type_code"], description=f["description"],
            requires_attachment=f["requires_attachment"],
            form_schema=json.dumps(f["schema"], ensure_ascii=False),
        )
        db.session.add(forms[f["code"]])
    db.session.flush()

    for form_code, mn, mx, duty_name, agr in AUTHORITIES:
        db.session.add(ApprovalAuthority(
            form_template_id=forms[form_code].id, min_amount=mn, max_amount=mx,
            final_duty_id=duties[duty_name].id,
            agreement_department_id=departments[agr].id if agr else None,
        ))

    for code, name, level, msg in VALIDATION_RULES:
        db.session.add(ValidationRule(code=code, name=name, level=level, message=msg))

    for order, s in enumerate(SCENARIOS, start=1):
        db.session.add(Scenario(
            title=s["title"], difficulty=s["difficulty"], description=s["description"],
            form_template_id=forms[s["form"]].id, learning_points=s["learning_points"],
            answer_criteria=json.dumps(s["criteria"], ensure_ascii=False), sort_order=order,
        ))

    # CYC-01: 사이클 템플릿 시드
    for tpl in CYCLE_TEMPLATES:
        db.session.add(CycleTemplate(
            code=tpl["code"], name=tpl["name"], description=tpl["description"],
            steps_json=json.dumps(tpl["steps"], ensure_ascii=False),
        ))

    db.session.commit()
