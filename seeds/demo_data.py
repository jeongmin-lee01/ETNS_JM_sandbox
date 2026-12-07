"""시연용 더미 데이터.

실제 결재 서비스(상신·자동결재 봇·반려·재상신·회수)를 그대로 거쳐 만들기 때문에
문서번호, 결재선 상태, 결재 이력, 알림, 시나리오 채점, 검증 로그가 서로 맞물립니다.
시각은 가상 시계로 지난 2주에 걸쳐 분산합니다.

실행: 첫 실행 시 자동, 또는 `flask --app run init-db --reset`
"""
import os
import random
import uuid
from datetime import date, datetime, timedelta

from flask import current_app
from sqlalchemy import event

from app.extensions import db
from app.models import (
    ApprovalLine, Attachment, Department, Document, Employee, FormTemplate, Notification,
    Scenario, ScenarioAttempt, User, ValidationLog,
)
from app.services import approval_service, notification_service, scoring_service
from app.services.approval_line_service import recommend_line
from app.services.doc_service import save_draft

APV, AGR, REF = ApprovalLine.APPROVAL, ApprovalLine.AGREEMENT, ApprovalLine.REFERENCE


# ------------------------------------------------------------------ 가상 시계
class _Clock:
    def __init__(self):
        self.active = False
        self.t = datetime.now()
        self.rng = random.Random(7)

    def limit(self):
        return datetime.now() - timedelta(minutes=1)

    def set(self, t):
        self.t = min(t, self.limit())

    def advance(self, minutes):
        self.set(self.t + timedelta(minutes=minutes))

    def tick(self):
        self.advance(self.rng.randint(4, 40))
        return self.t

    def peek(self):
        return self.t


CLOCK = _Clock()


class _FakeDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return CLOCK.tick()


_STAMP_FIELDS = ("created_at", "uploaded_at", "started_at", "updated_at")
_listeners_registered = False


def _stamp_insert(_mapper, _conn, target):
    if CLOCK.active:
        for f in _STAMP_FIELDS:
            if hasattr(target, f):
                setattr(target, f, CLOCK.peek())


def _stamp_update(_mapper, _conn, target):
    if CLOCK.active and hasattr(target, "updated_at"):
        target.updated_at = CLOCK.peek()


def _register_listeners():
    global _listeners_registered
    if not _listeners_registered:
        event.listen(db.Model, "before_insert", _stamp_insert, propagate=True)
        event.listen(db.Model, "before_update", _stamp_update, propagate=True)
        _listeners_registered = True


_PATCHED = (approval_service, scoring_service, notification_service)


# ------------------------------------------------------------------ 조회 헬퍼
def _user(username):
    return User.query.filter_by(username=username).one()


def _emp(name):
    return Employee.query.filter_by(name=name).one()


def _head(dept_code, level):
    dept = Department.query.filter_by(code=dept_code).one()
    return next(e for e in dept.employees if e.duty.level == level)


def _form(code):
    return FormTemplate.query.filter_by(code=code).one()


def _scenario(order):
    return Scenario.query.filter_by(sort_order=order).one()


def _day(days_ago):
    return (date.today() - timedelta(days=days_ago)).isoformat()


def _at(days_ago, hour, minute=0):
    d = datetime.now() - timedelta(days=days_ago)
    return d.replace(hour=hour, minute=minute, second=0, microsecond=0)


# ------------------------------------------------------------------ 첨부파일 (간단한 PDF)
def _pdf_bytes(lines):
    text = "BT /F1 14 Tf 60 780 Td 20 TL " + " ".join(
        f"({ln.replace('(', '[').replace(')', ']')}) '" for ln in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out, offsets = "%PDF-1.4\n", []
    for i, o in enumerate(objs, start=1):
        offsets.append(len(out.encode("latin-1")))
        out += f"{i} 0 obj\n{o}\nendobj\n"
    xref = len(out.encode("latin-1"))
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{off:010d} 00000 n \n" for off in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def _attach(doc, original_name, lines):
    folder = current_app.config["UPLOAD_FOLDER"]
    os.makedirs(folder, exist_ok=True)
    stored = f"demo_{uuid.uuid4().hex}.pdf"
    data = _pdf_bytes(["SANDBOX DEMO - SAMPLE DOCUMENT", ""] + lines)
    with open(os.path.join(folder, stored), "wb") as f:
        f.write(data)
    doc.attachments.append(Attachment(original_name=original_name, stored_path=stored,
                                      size=len(data), mime="application/pdf"))


# ------------------------------------------------------------------ 문서 생성 헬퍼
def _expense(expense_date, method, evidence, items, note="", ref=None, total=None):
    rows = [{"description": d, "account": a, "supply": s, "vat": v, "vendor": vd}
            for d, a, s, v, vd in items]
    return {
        "expense_date": expense_date, "payment_method": method, "evidence_type": evidence,
        "ref_document": ref, "items": rows,
        "total": total if total is not None else sum(r["supply"] + (r["vat"] or 0) for r in rows),
        "note": note,
    }


def _proposal(purpose, body, amount, exec_days_ahead):
    return {"purpose": purpose, "body": body, "amount": amount,
            "exec_date": (date.today() + timedelta(days=exec_days_ahead)).isoformat()}


def _draft(user, form_code, title, data, lines=None, attachments=(), scenario=None):
    """임시저장 문서 생성. lines=None이면 권한 매트릭스로 결재선 자동 추천."""
    form = _form(form_code)
    drafter = user.employee
    attempt = None
    if scenario:
        attempt = ScenarioAttempt(scenario_id=_scenario(scenario).id, user_id=user.id)
        db.session.add(attempt)
        db.session.flush()
    if lines is None:
        from app.services.doc_service import compute_total
        lines, _ = recommend_line(drafter, form.id, compute_total(form, data))
    doc = save_draft(None, form, drafter, title, data, lines,
                     scenario_attempt_id=attempt.id if attempt else None)
    for name, text in attachments:
        _attach(doc, name, text)
    db.session.flush()
    if attempt:
        attempt.document_id = doc.id
    db.session.commit()
    return doc


def _submit(doc, user, gap=25):
    CLOCK.advance(gap)
    ok, issues = approval_service.submit(doc, user, acknowledge_warnings=True)
    if not ok:
        raise RuntimeError(f"더미 문서 상신 실패: {doc.title} {issues}")
    return doc


def _resubmit(doc, user, changes, gap=180):
    CLOCK.advance(gap)
    new = approval_service.resubmit_copy(doc, user.employee)
    data = new.data
    data.update(changes)
    form = new.form_template
    specs = [(l.approver, l.line_type) for l in new.lines]
    save_draft(new, form, user.employee, new.title, data, specs)
    db.session.commit()
    return _submit(new, user, gap=20)


# ------------------------------------------------------------------ 시나리오별 더미 데이터
def _build():
    t1, t2, t3, adm = _user("trainee1"), _user("trainee2"), _user("trainee3"), _user("admin")
    e1, e2, e3, ea = t1.employee, t2.employee, t3.employee, adm.employee
    sal1_lead, dev_lead, ga_lead, hr_lead = (_head("SAL1", 2), _head("DEV", 2),
                                            _head("GA", 2), _head("HR", 2))

    # ---------------- 김신입 (영업1팀)
    CLOCK.set(_at(13, 10, 5))
    d = _draft(t1, "EXPENSE", "영업1팀 분기 마감 회식비 정산",
               _expense(_day(14), "법인카드", "카드영수증",
                        [("분기 마감 회식", "811", 318182, 31818, "한우마을 강남점")],
                        note="영업1팀 8명 참석"),
               lines=[(sal1_lead, APV), (ea, REF)],
               attachments=[("카드영수증_한우마을.pdf", ["Card receipt", "Hanwoo Maeul Gangnam", "KRW 350,000"])],
               scenario=1)
    _submit(d, t1)

    CLOCK.set(_at(11, 14, 20))
    d = _draft(t1, "EXPENSE", "(주)한빛유통 계약 논의 저녁 식사",
               _expense(_day(12), "법인카드", "카드영수증",
                        [("거래처 접대 식사", "813", 472727, 47273, "일식당 하루")]),
               attachments=[("카드영수증_하루.pdf", ["Card receipt", "KRW 520,000"])],
               scenario=2)
    _submit(d, t1)

    CLOCK.set(_at(9, 9, 40))
    d = _draft(t1, "EXPENSE", "사무용품(복사용지, 토너) 구매",
               _expense(_day(10), "현금", "간이영수증",
                        [("복사용지 및 토너 구매", "815", 48000, 0, "오피스문구")]),
               attachments=[("간이영수증_오피스문구.pdf", ["Simple receipt", "KRW 48,000"])],
               scenario=6)
    _submit(d, t1)  # 팀장(엄격) 봇이 VAL-07 경고로 반려
    _resubmit(d, t1, {"evidence_type": "현금영수증"})

    CLOCK.set(_at(6, 16, 0))
    d = _draft(t1, "VOUCHER", "11월 법인카드 대금 결제",
               {"voucher_date": _day(6), "summary": "11월 법인카드 이용대금 결제", "ref_document": None,
                "lines": [{"side": "차변", "account": "251", "amount": 1240000, "memo": "법인카드 미지급금"},
                          {"side": "대변", "account": "103", "amount": 1240000, "memo": "보통예금 이체"}]})
    _submit(d, t1)

    CLOCK.set(_at(0, 9, 10))
    d = _draft(t1, "PROPOSAL", "영업1팀 모니터 3대 구매 품의",
               _proposal("신규 영업사원 업무 환경 구축",
                         "영업1팀 신규 인원 3명 합류에 따라 27인치 모니터 3대를 구매하고자 합니다.\n"
                         "- 견적: 대당 350,000원 x 3대 = 1,050,000원 (VAT 포함)\n- 납품: 발주 후 3일 이내",
                         1050000, 10),
               lines=[(e3, AGR), (sal1_lead, APV)],
               attachments=[("모니터_견적서.pdf", ["Quotation", "27inch monitor x3", "KRW 1,050,000"])])
    _submit(d, t1)  # 총무팀 박새내(교육자) 합의 대기

    CLOCK.set(_at(1, 17, 30))
    _draft(t1, "EXPENSE", "거래처 미팅 다과비",
           _expense(_day(1), "법인카드", "카드영수증",
                    [("고객사 미팅 다과", "814", 40000, 4000, "")]),
           lines=[(sal1_lead, APV)])

    # ---------------- 이주니 (개발팀)
    CLOCK.set(_at(10, 11, 0))
    d = _draft(t2, "EXPENSE", "부산 고객사 방문 출장비 정산",
               _expense(_day(11), "법인카드", "카드영수증",
                        [("KTX 왕복", "812", 119600, 0, "코레일"),
                         ("숙박 1박", "812", 180000, 0, "해운대 비즈호텔"),
                         ("택시", "812", 25400, 0, "")]),
               lines=[(dev_lead, APV), (e1, REF)],
               attachments=[("출장_영수증_묶음.pdf", ["KTX 119,600", "Hotel 180,000", "Taxi 25,400"])],
               scenario=5)
    _submit(d, t2)

    CLOCK.set(_at(8, 10, 30))
    laptop = _draft(t2, "PROPOSAL", "신규 입사자 노트북 5대 구매 품의",
                    _proposal("12월 신규 입사자 업무용 장비 지급",
                              "다음 달 신규 입사자 5명 합류에 따라 업무용 노트북을 구매하고자 합니다.\n"
                              "- 견적: 대당 1,500,000원 x 5대 = 7,500,000원 (VAT 포함)\n"
                              "- 공급사: (주)테크원",
                              7500000, 13),
                    attachments=[("노트북_견적서_테크원.pdf", ["Quotation - Techone", "Laptop x5", "KRW 7,500,000"])],
                    scenario=3)
    _submit(laptop, t2)

    CLOCK.set(_at(3, 15, 10))
    d = _draft(t2, "EXPENSE", "노트북 구매대금 지급",
               _expense(_day(3), "계좌이체", "세금계산서",
                        [("업무용 노트북 5대", "815", 6818182, 681818, "(주)테크원")],
                        ref=laptop.id),
               attachments=[("세금계산서_테크원.pdf", ["Tax invoice", "Supply 6,818,182", "VAT 681,818"])],
               scenario=4)
    _submit(d, t2)  # 계정과목 오류(VAL-08) 경고 → 팀장 봇 반려

    CLOCK.set(_at(2, 15, 0))
    d = _draft(t2, "PROPOSAL", "사내 기술세미나 외부 강사 초빙 품의",
               _proposal("개발팀 역량 강화",
                         "클라우드 아키텍처 주제로 외부 강사를 초빙하여 사내 세미나를 진행하고자 합니다.\n"
                         "- 강사료: 600,000원\n- 대상: 개발팀, 기획팀 20명\n- 교육 담당 부서인 인사팀 합의 요청",
                         600000, 9),
               lines=[(ea, AGR), (dev_lead, APV)])
    _submit(d, t2)  # 관리자(한관리) 합의 대기 - 24시간 경과

    CLOCK.set(_at(0, 8, 50))
    _draft(t2, "EXPENSE", "개발팀 야근 식대",
           _expense(_day(0), "법인카드", "카드영수증",
                    [("배포 대응 야근 식대", "811", 72727, 7273, "김밥천국")]),
           lines=[(dev_lead, APV)])

    # ---------------- 박새내 (총무팀)
    CLOCK.set(_at(12, 13, 0))
    d = _draft(t3, "EXPENSE", "총무팀 송년 회식비",
               _expense(_day(13), "현금", "카드영수증",
                        [("송년 회식", "811", 318182, 31818, "고깃집 화로")]),
               attachments=[("영수증_화로.pdf", ["Receipt", "KRW 350,000"])],
               scenario=1)
    _submit(d, t3)

    CLOCK.set(_at(7, 10, 0))
    d = _draft(t3, "EXPENSE", "복사용지 및 토너 구매",
               _expense(_day(7), "법인카드", "카드영수증",
                        [("복사용지 A4 20박스", "815", 180000, 18000, "오피스디포"),
                         ("프린터 토너", "815", 80000, 8000, "오피스디포")]),
               attachments=[("카드영수증_오피스디포.pdf", ["Card receipt", "KRW 286,000"])])
    _submit(d, t3)

    CLOCK.set(_at(4, 14, 30))
    d = _draft(t3, "EXPENSE", "거래처 서류 퀵서비스 비용",
               _expense(_day(4), "현금", "간이영수증",
                        [("계약서 퀵 발송", "817", 52000, 0, "번개퀵")]),
               attachments=[("간이영수증_번개퀵.pdf", ["Simple receipt", "KRW 52,000"])])
    _submit(d, t3)  # VAL-07 경고 → 팀장 봇 반려

    CLOCK.set(_at(2, 9, 30))
    d = _draft(t3, "PROPOSAL", "회의실 의자 교체 품의",
               _proposal("노후 비품 교체",
                         "3층 대회의실 의자 12개가 노후되어 교체하고자 합니다.\n- 예상 금액 1,440,000원",
                         1440000, 14),
               lines=[(ea, AGR), (ga_lead, APV)])
    _submit(d, t3)
    CLOCK.advance(35)
    approval_service.withdraw(d, e3)  # 관리자 확인 전 회수

    CLOCK.set(_at(0, 10, 15))
    d = _draft(t3, "PROPOSAL", "신입사원 교육 다과 준비 품의",
               _proposal("12월 신입사원 교육 운영 지원",
                         "신입사원 전자결재 교육(3일) 기간 다과를 준비하고자 합니다.\n"
                         "- 예상 금액: 300,000원\n- 교육 주관 부서인 인사팀 합의 요청",
                         300000, 5),
               lines=[(ea, AGR), (ga_lead, APV), (e2, REF)])
    _submit(d, t3)  # 관리자 합의 대기, 이주니 참조

    CLOCK.set(_at(0, 11, 0))
    d = _draft(t3, "PROPOSAL", "2층 사무실 좌석 재배치 품의",
               _proposal("영업1팀 증원에 따른 좌석 재배치",
                         "영업1팀 신규 인원 합류로 2층 좌석을 재배치하고자 합니다.\n"
                         "- 이사 업체 비용: 450,000원\n- 영업1팀 의견 확인을 위해 합의 요청",
                         450000, 7),
               lines=[(e1, AGR), (ga_lead, APV)])
    _submit(d, t3)  # 영업1팀 김신입(교육자) 합의 대기

    CLOCK.set(_at(1, 16, 40))
    _draft(t3, "VOUCHER", "노트북 구매대금 지급 전표",
           {"voucher_date": _day(1), "summary": "노트북 구매대금 이체", "ref_document": None,
            "lines": [{"side": "차변", "account": "212", "amount": 6818182, "memo": "노트북 5대"},
                      {"side": "차변", "account": "135", "amount": 681818, "memo": "부가세"},
                      {"side": "대변", "account": "103", "amount": 7000000, "memo": "보통예금"}]},
           scenario=7)

    # ---------------- 한관리 (관리자 · 인사팀)
    CLOCK.set(_at(12, 9, 0))
    d = _draft(adm, "PROPOSAL", "12월 신입사원 전자결재 교육 운영 품의",
               _proposal("신입사원 전자결재 실습 교육 운영",
                         "신입사원 3명을 대상으로 전자결재 실습 교육을 운영하고자 합니다.\n"
                         "- 기간: 3일\n- 교재 인쇄 및 실습 환경 구축 비용 포함",
                         2400000, 3),
               attachments=[("교육운영계획서.pdf", ["Training plan", "3 days", "KRW 2,400,000"])])
    _submit(d, adm)

    CLOCK.set(_at(5, 15, 0))
    d = _draft(adm, "EXPENSE", "교육 교재 인쇄비",
               _expense(_day(5), "계좌이체", "세금계산서",
                        [("전자결재 실습 교재 인쇄", "816", 300000, 30000, "한빛인쇄")]),
               attachments=[("세금계산서_한빛인쇄.pdf", ["Tax invoice", "KRW 330,000"])])
    _submit(d, adm)

    CLOCK.set(_at(1, 10, 20))
    d = _draft(adm, "PROPOSAL", "전자결재 실습실 PC 점검 및 업데이트 품의",
               _proposal("실습 환경 안정화",
                         "신입사원 교육 전 실습실 PC 10대의 점검과 소프트웨어 업데이트를 진행하고자 합니다.\n"
                         "- 외부 점검 비용: 400,000원\n- 개발팀 기술 검토 합의 요청",
                         400000, 4),
               lines=[(e2, AGR), (hr_lead, APV), (e3, REF)])
    _submit(d, adm)  # 개발팀 이주니(교육자) 합의 대기, 박새내 참조

    CLOCK.set(_at(0, 8, 30))
    _draft(adm, "PROPOSAL", "2027년 1분기 직무교육 계획 품의",
           _proposal("1분기 직무교육 운영", "", 0, 30), lines=[(hr_lead, APV)])

    return t1, t2, t3, adm


# ------------------------------------------------------------------ 검증 로그 / 알림
_ERROR_HISTORY = {  # 상신 시도 중 발생한 오류 (교육자별 규칙: 횟수)
    "trainee1": {"VAL-12": 3, "VAL-02": 2, "VAL-01": 2, "VAL-04": 1},
    "trainee2": {"VAL-04": 3, "VAL-13": 2, "VAL-01": 2, "VAL-05": 1, "VAL-02": 1},
    "trainee3": {"VAL-02": 3, "VAL-12": 2, "VAL-03": 2, "VAL-06": 1, "VAL-01": 1},
}
_WARNING_HISTORY = {
    "trainee1": {"VAL-11": 2, "VAL-09": 1},
    "trainee2": {"VAL-08": 2},
    "trainee3": {"VAL-07": 1, "VAL-11": 1},
}


def _validation_logs(users):
    rng = random.Random(11)
    for u in users:
        for level, table in (("ERROR", _ERROR_HISTORY), ("WARNING", _WARNING_HISTORY)):
            for code, cnt in table.get(u.username, {}).items():
                for _ in range(cnt):
                    CLOCK.set(_at(rng.randint(1, 13), rng.randint(9, 18), rng.randint(0, 59)))
                    db.session.add(ValidationLog(user_id=u.id, rule_code=code, level=level))
                    db.session.flush()
    CLOCK.set(_at(0, 9, 0))
    for u in users:
        notification_service.check_repeated_errors(u)
    db.session.commit()


def _delays():
    """24시간 넘게 처리되지 않은 결재 → 관리자 지연 알림."""
    CLOCK.set(datetime.now())
    notification_service.check_delays()
    db.session.commit()


def _mark_old_notifications_read():
    cutoff = datetime.now() - timedelta(days=2)
    Notification.query.filter(Notification.created_at < cutoff).update({"is_read": True})
    db.session.commit()


# ------------------------------------------------------------------ 진입점
def seed_demo():
    """더미 데이터 입력. 문서가 이미 있으면 아무것도 하지 않는다."""
    if Document.query.first() or not User.query.filter_by(username="trainee1").first():
        return False
    _register_listeners()
    originals = {m: m.datetime for m in _PATCHED}
    CLOCK.rng = random.Random(7)
    CLOCK.active = True
    try:
        for m in _PATCHED:
            m.datetime = _FakeDatetime
        with current_app.test_request_context():
            t1, t2, t3, adm = _build()
            _validation_logs([t1, t2, t3])
            _delays()
    finally:
        for m, dt in originals.items():
            m.datetime = dt
        CLOCK.active = False
    _mark_old_notifications_read()
    return True


def describe():
    """간단한 요약 (CLI 출력용)."""
    rows = db.session.query(Document.status, db.func.count(Document.id)).group_by(Document.status).all()
    return ", ".join(f"{s}:{c}" for s, c in rows) + f" / 알림 {Notification.query.count()}건"

