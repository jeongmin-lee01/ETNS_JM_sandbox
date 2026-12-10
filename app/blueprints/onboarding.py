"""ONB — 신규 입사자 온보딩.

구성:
  · 회사 매뉴얼  (`/onboarding/manual`)      : 조직·결재 규정·계정과목·복리후생·계약 원칙
  · 인수인계서   (`/onboarding/handover`)    : 가상 전임자가 남긴 담당 업무 인계
  · 시뮬레이션   (`/onboarding/simulations`) : 계약서 2종(NDA/용역) 작성 실습 — 현재는 실습 시나리오 페이지로 통합
  · 매뉴얼 퀴즈  (`/onboarding/quizzes*`)    : AI 생성 4지선다 자동 채점

각 기능은 **교육생 홈(`/`)**의 3박스에서 진입하므로 별도 "온보딩 홈"은 두지 않는다.
결재 로직은 기존 /documents·/scenarios 경로를 그대로 사용한다.
"""
from datetime import datetime

from flask import Blueprint, abort, flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from ..extensions import db
from ..models import (
    ApprovalAuthority, Department, FormTemplate, OnbDoc, QuizAnswer, QuizAttempt, QuizQuestion,
    QuizSet, Scenario, ScenarioAttempt, UserDocMemo, UserMemo,
)
from ..services.doc_service import parse_int
from . import employee_required

bp = Blueprint("onboarding", __name__, url_prefix="/onboarding")

CONTRACT_FORMS = ("NDA", "SERVICE")


def _simulations_progress():
    """시뮬레이션 CTA 카드에 N/M 뱃지로 표시할 진행도."""
    if not current_user.is_authenticated or current_user.employee is None:
        return {"total": 0, "done": 0}
    scenarios = (Scenario.query.join(FormTemplate)
                 .filter(FormTemplate.code.in_(CONTRACT_FORMS),
                         Scenario.is_active.is_(True)).all())
    attempts = {a.scenario_id: a for a in
                ScenarioAttempt.query.filter_by(user_id=current_user.id)}
    done = sum(1 for s in scenarios
               if attempts.get(s.id) and attempts[s.id].status == ScenarioAttempt.COMPLETED)
    return {"total": len(scenarios), "done": done}


@bp.route("/")
@login_required
def index():
    """/onboarding 직접 진입 시 교육생 홈으로. (레거시 호환)"""
    return redirect(url_for("main.home"))


def doc_context():
    """온보딩 문서의 조직도·결재권한표 블록이 쓰는 DB 데이터 (교육생·관리자 화면 공용)."""
    departments = Department.query.order_by(Department.sort_order, Department.id).all()
    authorities = (ApprovalAuthority.query.join(ApprovalAuthority.form_template)
                   .order_by(FormTemplate.id, ApprovalAuthority.min_amount).all())
    authorities_by_form = {}
    for a in authorities:
        authorities_by_form.setdefault(a.form_template, []).append(a)
    return {"departments": departments, "authorities_by_form": authorities_by_form}


MEMO_SLUGS = ("manual", "handover")   # 메모장이 있는 문서


def _memo_for(slug):
    """현재 사용자의 문서별 메모. 매뉴얼은 예전 단일 메모(user_memos)가 있으면 이어서 보여 준다."""
    memo = UserDocMemo.query.filter_by(user_id=current_user.id, doc_slug=slug).first()
    if memo is None and slug == "manual":
        return UserMemo.query.filter_by(user_id=current_user.id).first()
    return memo


def _published_doc(slug):
    doc = OnbDoc.query.filter_by(slug=slug).first_or_404()
    if not doc.is_published and not current_user.is_admin:
        abort(404)
    return doc


@bp.route("/manual")
@login_required
def manual():
    """회사 매뉴얼 (내용은 관리자가 수정 가능. 조직도·결재권한표 블록은 DB에서 조회)."""
    return render_template("onboarding/doc.html", doc=_published_doc("manual"),
                           memo=_memo_for("manual"), show_memo=True, **doc_context())


@bp.route("/docs/<slug>")
@login_required
def doc_page(slug):
    """관리자가 만든 추가 온보딩 문서(인사 매뉴얼 등)."""
    if slug in OnbDoc.SYSTEM_SLUGS:
        return redirect(url_for("onboarding.manual" if slug == "manual" else "onboarding.handover"))
    return render_template("onboarding/doc.html", doc=_published_doc(slug), memo=None,
                           show_memo=False, **doc_context())


MEMO_MAX_LEN = 20000


@bp.route("/memo", methods=["POST"])
@login_required
def memo_save():
    """온보딩 문서 개인 메모장 저장 (사용자 × 문서당 1개, upsert)."""
    slug = request.form.get("slug", "manual")
    if slug not in MEMO_SLUGS:
        abort(400)
    content = (request.form.get("content") or "")[:MEMO_MAX_LEN]
    memo = UserDocMemo.query.filter_by(user_id=current_user.id, doc_slug=slug).first()
    if memo is None:
        memo = UserDocMemo(user_id=current_user.id, doc_slug=slug)
        db.session.add(memo)
    memo.content = content
    memo.updated_at = datetime.now()
    db.session.commit()
    flash("메모를 저장했습니다.", "success")
    return redirect(url_for("onboarding.manual" if slug == "manual" else "onboarding.handover") + "#memo")



@bp.route("/handover")
@employee_required
def handover():
    """가상 전임자의 인수인계서 (내용은 관리자가 수정 가능)."""
    return render_template("onboarding/doc.html", doc=_published_doc("handover"),
                           memo=_memo_for("handover"), show_memo=True, **doc_context())


def home_progress():
    """교육생 홈에서 쓰는 요약 데이터(시뮬레이션 진행도 + 퀴즈 수)."""
    return {"simulations": _simulations_progress(),
            "quiz_count": QuizSet.query.filter_by(is_published=True).count()}


@bp.route("/quizzes")
@login_required
def quizzes():
    """공개된 퀴즈 세트 목록 + 내 최고 점수."""
    sets = (QuizSet.query.filter_by(is_published=True)
            .order_by(QuizSet.created_at.desc()).all())
    my_best = {}
    if current_user.is_authenticated:
        for a in QuizAttempt.query.filter_by(user_id=current_user.id,
                                             status=QuizAttempt.SUBMITTED).all():
            prev = my_best.get(a.quiz_set_id)
            if prev is None or (a.score or 0) > (prev.score or 0):
                my_best[a.quiz_set_id] = a
    return render_template("onboarding/quizzes.html", sets=sets, my_best=my_best)


@bp.route("/quizzes/<int:qid>/take", methods=["GET", "POST"])
@login_required
def quiz_take(qid):
    qset = QuizSet.query.get_or_404(qid)
    if not qset.is_published and not current_user.is_admin:
        abort(404)

    if request.method == "POST":
        # 채점 + 응시 기록 저장
        attempt = QuizAttempt(quiz_set_id=qset.id, user_id=current_user.id,
                              total_count=len(qset.questions))
        db.session.add(attempt)
        db.session.flush()
        correct = 0
        for q in qset.questions:
            raw = request.form.get(f"q_{q.id}")
            chosen = parse_int(raw)
            if chosen is None:
                chosen = -1
            is_correct = chosen == q.correct_index
            if is_correct:
                correct += 1
            db.session.add(QuizAnswer(attempt_id=attempt.id, question_id=q.id,
                                      chosen_index=chosen, is_correct=is_correct))
        attempt.correct_count = correct
        attempt.score = round(correct / len(qset.questions) * 100) if qset.questions else 0
        attempt.status = QuizAttempt.SUBMITTED
        attempt.submitted_at = datetime.now()
        db.session.commit()
        return redirect(url_for("onboarding.quiz_result", aid=attempt.id))

    return render_template("onboarding/quiz_take.html", qset=qset)


@bp.route("/quizzes/attempts/<int:aid>")
@login_required
def quiz_result(aid):
    attempt = QuizAttempt.query.get_or_404(aid)
    if attempt.user_id != current_user.id and not current_user.is_admin:
        abort(403)
    answer_map = {a.question_id: a for a in attempt.answers}
    return render_template("onboarding/quiz_result.html",
                           attempt=attempt, qset=attempt.quiz_set, answer_map=answer_map)


@bp.route("/simulations")
@employee_required
def simulations():
    """계약서 시뮬레이션은 실습 시나리오 페이지로 통합됨 (레거시 URL 호환)."""
    return redirect(url_for("scenarios.index"))
