import json
from datetime import datetime

from flask_login import UserMixin
from werkzeug.security import check_password_hash, generate_password_hash

from .extensions import db, login_manager


def now():
    return datetime.now()


class JsonMixin:
    @staticmethod
    def _load(value, default):
        if not value:
            return default
        try:
            return json.loads(value)
        except (TypeError, ValueError):
            return default


# ---------------------------------------------------------------- 계정
class User(UserMixin, db.Model):
    __tablename__ = "users"
    ROLE_TRAINEE = "TRAINEE"
    ROLE_ADMIN = "ADMIN"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, default=ROLE_TRAINEE)
    employee_id = db.Column(db.Integer, db.ForeignKey("employees.id"), unique=True)
    is_active_flag = db.Column("is_active", db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=now)

    employee = db.relationship("Employee", back_populates="user")

    def set_password(self, raw):
        self.password_hash = generate_password_hash(raw)

    def check_password(self, raw):
        return check_password_hash(self.password_hash, raw)

    @property
    def is_active(self):
        return self.is_active_flag

    @property
    def is_admin(self):
        return self.role == self.ROLE_ADMIN

    @property
    def display_name(self):
        if self.employee:
            return self.employee.name
        return self.username


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, int(user_id))


# ---------------------------------------------------------------- 조직
class Company(db.Model):
    __tablename__ = "companies"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)


class Department(db.Model):
    __tablename__ = "departments"
    id = db.Column(db.Integer, primary_key=True)
    company_id = db.Column(db.Integer, db.ForeignKey("companies.id"), nullable=False)
    parent_id = db.Column(db.Integer, db.ForeignKey("departments.id"))
    name = db.Column(db.String(100), nullable=False)
    code = db.Column(db.String(20), unique=True, nullable=False)
    sort_order = db.Column(db.Integer, default=0)

    parent = db.relationship("Department", remote_side=[id], backref="children")
    employees = db.relationship("Employee", back_populates="department")

    @property
    def path(self):
        names, d = [], self
        while d:
            names.append(d.name)
            d = d.parent
        return " > ".join(reversed(names))


class Position(db.Model):
    """직급 (rank가 클수록 상위)."""
    __tablename__ = "positions"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), nullable=False)
    rank = db.Column(db.Integer, nullable=False)


class Duty(db.Model):
    """직책 (level이 클수록 상위: 팀원1, 팀장2, 본부장3, 대표4)."""
    __tablename__ = "duties"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(30), nullable=False)
    level = db.Column(db.Integer, nullable=False)


class Employee(db.Model, JsonMixin):
    __tablename__ = "employees"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(50), nullable=False)
    department_id = db.Column(db.Integer, db.ForeignKey("departments.id"), nullable=False)
    position_id = db.Column(db.Integer, db.ForeignKey("positions.id"), nullable=False)
    duty_id = db.Column(db.Integer, db.ForeignKey("duties.id"), nullable=False)
    # 자동 결재 봇 규칙 {"mode": "strict" | "lenient"}
    bot_rule = db.Column(db.Text, default='{"mode": "lenient"}')

    department = db.relationship("Department", back_populates="employees")
    position = db.relationship("Position")
    duty = db.relationship("Duty")
    user = db.relationship("User", back_populates="employee", uselist=False)

    @property
    def is_virtual(self):
        """로그인 계정이 연결되지 않은 사원은 가상 사원(봇이 결재)."""
        return self.user is None or not self.user.is_active

    @property
    def bot_mode(self):
        return self._load(self.bot_rule, {}).get("mode", "lenient")

    @property
    def label(self):
        return f"{self.name} {self.position.name}"

    @property
    def full_label(self):
        return f"{self.department.name} {self.name} {self.position.name}({self.duty.name})"


# ---------------------------------------------------------------- 양식 / 마스터
class FormTemplate(db.Model, JsonMixin):
    __tablename__ = "form_templates"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(50), nullable=False)
    type_code = db.Column(db.String(10), nullable=False)  # 문서번호용 (PRO/EXP/VOU)
    description = db.Column(db.String(255))
    form_schema = db.Column(db.Text, nullable=False)
    requires_attachment = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)

    @property
    def schema(self):
        return self._load(self.form_schema, {"fields": []})


class AccountCode(db.Model):
    __tablename__ = "account_codes"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(10), unique=True, nullable=False)
    name = db.Column(db.String(50), nullable=False)
    keywords = db.Column(db.String(255), default="")  # 콤마 구분

    @property
    def keyword_list(self):
        return [k.strip() for k in (self.keywords or "").split(",") if k.strip()]


class ApprovalAuthority(db.Model):
    """결재 권한 매트릭스: 문서유형 x 금액구간 -> 최종 결재 직책."""
    __tablename__ = "approval_authorities"
    id = db.Column(db.Integer, primary_key=True)
    form_template_id = db.Column(db.Integer, db.ForeignKey("form_templates.id"), nullable=False)
    min_amount = db.Column(db.Integer, nullable=False, default=0)
    max_amount = db.Column(db.Integer)  # None = 상한 없음 (미만 기준)
    final_duty_id = db.Column(db.Integer, db.ForeignKey("duties.id"), nullable=False)
    agreement_department_id = db.Column(db.Integer, db.ForeignKey("departments.id"))

    form_template = db.relationship("FormTemplate")
    final_duty = db.relationship("Duty")
    agreement_department = db.relationship("Department")


# ---------------------------------------------------------------- 문서 / 결재
class Document(db.Model, JsonMixin):
    __tablename__ = "documents"
    DRAFT, IN_PROGRESS, ADMIN_REVIEW, APPROVED, REJECTED, WITHDRAWN = (
        "DRAFT", "IN_PROGRESS", "ADMIN_REVIEW", "APPROVED", "REJECTED", "WITHDRAWN")
    STATUS_LABELS = {
        DRAFT: "임시저장", IN_PROGRESS: "결재진행", ADMIN_REVIEW: "관리자 검토 대기",
        APPROVED: "결재완료", REJECTED: "반려", WITHDRAWN: "회수",
    }

    id = db.Column(db.Integer, primary_key=True)
    doc_no = db.Column(db.String(40), unique=True)
    form_template_id = db.Column(db.Integer, db.ForeignKey("form_templates.id"), nullable=False)
    drafter_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    title = db.Column(db.String(200), nullable=False, default="")
    content = db.Column(db.Text, default="{}")
    total_amount = db.Column(db.Integer, default=0)
    status = db.Column(db.String(20), nullable=False, default=DRAFT)
    current_step = db.Column(db.Integer, default=0)
    parent_document_id = db.Column(db.Integer, db.ForeignKey("documents.id"))
    ref_document_id = db.Column(db.Integer, db.ForeignKey("documents.id"))
    version = db.Column(db.Integer, default=1)
    scenario_attempt_id = db.Column(db.Integer, db.ForeignKey("scenario_attempts.id"))
    submitted_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)
    created_at = db.Column(db.DateTime, default=now)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    form_template = db.relationship("FormTemplate")
    drafter = db.relationship("Employee")
    parent_document = db.relationship("Document", remote_side=[id], foreign_keys=[parent_document_id])
    ref_document = db.relationship("Document", remote_side=[id], foreign_keys=[ref_document_id])
    lines = db.relationship("ApprovalLine", back_populates="document",
                            order_by="ApprovalLine.step", cascade="all, delete-orphan")
    histories = db.relationship("ApprovalHistory", back_populates="document",
                                order_by="ApprovalHistory.created_at", cascade="all, delete-orphan")
    attachments = db.relationship("Attachment", back_populates="document", cascade="all, delete-orphan")
    scenario_attempt = db.relationship("ScenarioAttempt", foreign_keys=[scenario_attempt_id])

    @property
    def data(self):
        return self._load(self.content, {})

    @property
    def status_label(self):
        return self.STATUS_LABELS.get(self.status, self.status)

    @property
    def sequential_lines(self):
        return [l for l in self.lines if l.line_type in (ApprovalLine.APPROVAL, ApprovalLine.AGREEMENT)]

    @property
    def reference_lines(self):
        return [l for l in self.lines if l.line_type == ApprovalLine.REFERENCE]

    @property
    def current_line(self):
        for l in self.sequential_lines:
            if l.status == ApprovalLine.PENDING:
                return l
        return None


class ApprovalLine(db.Model):
    __tablename__ = "approval_lines"
    APPROVAL, AGREEMENT, REFERENCE = "APPROVAL", "AGREEMENT", "REFERENCE"
    TYPE_LABELS = {APPROVAL: "결재", AGREEMENT: "합의", REFERENCE: "참조"}
    WAITING, PENDING, APPROVED, REJECTED, SKIPPED, REF = (
        "WAITING", "PENDING", "APPROVED", "REJECTED", "SKIPPED", "REF")
    STATUS_LABELS = {WAITING: "대기", PENDING: "결재중", APPROVED: "승인",
                     REJECTED: "반려", SKIPPED: "전결생략", REF: "참조"}

    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=False)
    step = db.Column(db.Integer, nullable=False, default=0)
    approver_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    line_type = db.Column(db.String(20), nullable=False, default=APPROVAL)
    status = db.Column(db.String(20), nullable=False, default=WAITING)
    comment = db.Column(db.Text)
    read_at = db.Column(db.DateTime)
    acted_at = db.Column(db.DateTime)
    pending_since = db.Column(db.DateTime)

    document = db.relationship("Document", back_populates="lines")
    approver = db.relationship("Employee")

    @property
    def type_label(self):
        return self.TYPE_LABELS.get(self.line_type, self.line_type)

    @property
    def status_label(self):
        if self.line_type == self.AGREEMENT and self.status == self.APPROVED:
            return "동의"
        if self.line_type == self.AGREEMENT and self.status == self.REJECTED:
            return "부동의"
        return self.STATUS_LABELS.get(self.status, self.status)


class ApprovalHistory(db.Model):
    __tablename__ = "approval_histories"
    ACTION_LABELS = {
        "SUBMIT": "상신", "APPROVE": "승인", "AGREE": "합의(동의)", "REJECT": "반려",
        "DISAGREE": "합의(부동의)", "RESUBMIT": "재상신", "WITHDRAW": "회수",
        "FINAL_DELEGATE": "전결 승인",
        "ADMIN_APPROVE": "관리자 승인", "ADMIN_REJECT": "관리자 반려",
    }
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=False)
    actor_id = db.Column(db.Integer, db.ForeignKey("employees.id"), nullable=False)
    action = db.Column(db.String(20), nullable=False)
    comment = db.Column(db.Text)
    is_bot = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=now)

    document = db.relationship("Document", back_populates="histories")
    actor = db.relationship("Employee")

    @property
    def action_label(self):
        return self.ACTION_LABELS.get(self.action, self.action)


class Attachment(db.Model):
    __tablename__ = "attachments"
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=False)
    original_name = db.Column(db.String(255), nullable=False)
    stored_path = db.Column(db.String(255), nullable=False)
    size = db.Column(db.Integer, default=0)
    mime = db.Column(db.String(100))
    uploaded_at = db.Column(db.DateTime, default=now)

    document = db.relationship("Document", back_populates="attachments")


# ---------------------------------------------------------------- 알림
class Notification(db.Model):
    __tablename__ = "notifications"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    type = db.Column(db.String(30), nullable=False)
    message = db.Column(db.String(255), nullable=False)
    link_url = db.Column(db.String(255))
    dedupe_key = db.Column(db.String(100))
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=now)

    user = db.relationship("User")


# ---------------------------------------------------------------- 시나리오
class Scenario(db.Model, JsonMixin):
    __tablename__ = "scenarios"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    difficulty = db.Column(db.String(10), default="초급")
    description = db.Column(db.Text, nullable=False)
    form_template_id = db.Column(db.Integer, db.ForeignKey("form_templates.id"), nullable=False)
    answer_criteria = db.Column(db.Text, default="{}")
    learning_points = db.Column(db.Text, default="")
    time_limit_min = db.Column(db.Integer, default=30)
    is_active = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    cycle_id = db.Column(db.Integer, db.ForeignKey("cycles.id"))
    cycle_order = db.Column(db.Integer, default=0)

    form_template = db.relationship("FormTemplate")
    cycle = db.relationship("Cycle", back_populates="scenarios")

    @property
    def criteria(self):
        return self._load(self.answer_criteria, {})


# ---------------------------------------------------------------- 사이클 (CYC-01)
class CycleTemplate(db.Model, JsonMixin):
    """관리자가 사이클 시나리오를 작성할 때 뼈대로 사용하는 템플릿."""
    __tablename__ = "cycle_templates"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default="")
    steps_json = db.Column(db.Text, default="[]")

    @property
    def steps(self):
        return self._load(self.steps_json, [])


class Cycle(db.Model):
    """관리자가 등록한 사이클. 여러 시나리오를 묶는다."""
    __tablename__ = "cycles"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    description = db.Column(db.Text, default="")
    template_code = db.Column(db.String(30))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=now)

    scenarios = db.relationship(
        "Scenario", order_by="Scenario.cycle_order", back_populates="cycle")


class ScenarioAttempt(db.Model, JsonMixin):
    __tablename__ = "scenario_attempts"
    IN_PROGRESS, SUBMITTED, COMPLETED = "IN_PROGRESS", "SUBMITTED", "COMPLETED"
    STATUS_LABELS = {IN_PROGRESS: "작성중", SUBMITTED: "제출(결재중)", COMPLETED: "완료"}

    id = db.Column(db.Integer, primary_key=True)
    scenario_id = db.Column(db.Integer, db.ForeignKey("scenarios.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    document_id = db.Column(db.Integer)  # 최신 문서 id (순환 FK 회피)
    status = db.Column(db.String(20), default=IN_PROGRESS)
    score = db.Column(db.Integer)
    result_detail = db.Column(db.Text)
    submit_count = db.Column(db.Integer, default=0)
    started_at = db.Column(db.DateTime, default=now)
    submitted_at = db.Column(db.DateTime)
    completed_at = db.Column(db.DateTime)

    scenario = db.relationship("Scenario")
    user = db.relationship("User")
    document = db.relationship(
        "Document", primaryjoin="foreign(ScenarioAttempt.document_id) == Document.id", viewonly=True)

    @property
    def detail(self):
        return self._load(self.result_detail, [])

    @property
    def status_label(self):
        return self.STATUS_LABELS.get(self.status, self.status)


# ---------------------------------------------------------------- 검증
class ValidationRule(db.Model):
    __tablename__ = "validation_rules"
    ERROR, WARNING = "ERROR", "WARNING"
    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(20), unique=True, nullable=False)
    name = db.Column(db.String(100), nullable=False)
    level = db.Column(db.String(10), nullable=False, default=ERROR)
    message = db.Column(db.String(255), nullable=False)
    is_active = db.Column(db.Boolean, default=True)


class ValidationLog(db.Model):
    __tablename__ = "validation_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"))
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"))
    rule_code = db.Column(db.String(20), nullable=False)
    level = db.Column(db.String(10), nullable=False)
    field = db.Column(db.String(50))
    created_at = db.Column(db.DateTime, default=now)


class AdminAuditLog(db.Model):
    __tablename__ = "admin_audit_logs"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    action = db.Column(db.String(255), nullable=False)
    created_at = db.Column(db.DateTime, default=now)

    user = db.relationship("User")


# ---------------------------------------------------------------- QUIZ (매뉴얼 이해도)
class QuizSet(db.Model):
    """관리자가 생성한 매뉴얼 이해도 퀴즈 세트."""
    __tablename__ = "quiz_sets"
    id = db.Column(db.Integer, primary_key=True)
    title = db.Column(db.String(200), nullable=False)
    topic = db.Column(db.String(100), default="")  # 주제 (예: 결재 권한, 계정과목)
    difficulty = db.Column(db.String(10), default="초급")
    source = db.Column(db.String(20), default="AI")  # AI / FALLBACK / MANUAL
    model = db.Column(db.String(50), default="")     # 실제 사용 모델명
    created_by = db.Column(db.Integer, db.ForeignKey("users.id"))
    is_published = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=now)

    creator = db.relationship("User")
    questions = db.relationship("QuizQuestion", back_populates="quiz_set",
                                order_by="QuizQuestion.sort_order",
                                cascade="all, delete-orphan")
    attempts = db.relationship("QuizAttempt", back_populates="quiz_set",
                               cascade="all, delete-orphan")

    @property
    def question_count(self):
        return len(self.questions)

    @property
    def attempt_count(self):
        return QuizAttempt.query.filter_by(quiz_set_id=self.id,
                                           status=QuizAttempt.SUBMITTED).count()

    @property
    def avg_score(self):
        subs = [a.score for a in self.attempts if a.status == QuizAttempt.SUBMITTED and a.score is not None]
        return round(sum(subs) / len(subs), 1) if subs else None


class QuizQuestion(db.Model, JsonMixin):
    """개별 4지선다 문항."""
    __tablename__ = "quiz_questions"
    id = db.Column(db.Integer, primary_key=True)
    quiz_set_id = db.Column(db.Integer, db.ForeignKey("quiz_sets.id"), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    question = db.Column(db.Text, nullable=False)
    choices_json = db.Column(db.Text, nullable=False)  # ["A", "B", "C", "D"]
    correct_index = db.Column(db.Integer, nullable=False)
    explanation = db.Column(db.Text, default="")

    quiz_set = db.relationship("QuizSet", back_populates="questions")

    @property
    def choices(self):
        return self._load(self.choices_json, [])


class QuizAttempt(db.Model):
    """교육자의 응시 기록."""
    __tablename__ = "quiz_attempts"
    IN_PROGRESS, SUBMITTED = "IN_PROGRESS", "SUBMITTED"
    STATUS_LABELS = {IN_PROGRESS: "진행 중", SUBMITTED: "완료"}

    id = db.Column(db.Integer, primary_key=True)
    quiz_set_id = db.Column(db.Integer, db.ForeignKey("quiz_sets.id"), nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    status = db.Column(db.String(20), default=IN_PROGRESS)
    score = db.Column(db.Integer)         # 0~100
    correct_count = db.Column(db.Integer, default=0)
    total_count = db.Column(db.Integer, default=0)
    started_at = db.Column(db.DateTime, default=now)
    submitted_at = db.Column(db.DateTime)

    quiz_set = db.relationship("QuizSet", back_populates="attempts")
    user = db.relationship("User")
    answers = db.relationship("QuizAnswer", back_populates="attempt",
                              cascade="all, delete-orphan")


class QuizAnswer(db.Model):
    """응시 시 각 문항별 선택."""
    __tablename__ = "quiz_answers"
    id = db.Column(db.Integer, primary_key=True)
    attempt_id = db.Column(db.Integer, db.ForeignKey("quiz_attempts.id"), nullable=False)
    question_id = db.Column(db.Integer, db.ForeignKey("quiz_questions.id"), nullable=False)
    chosen_index = db.Column(db.Integer, nullable=False)
    is_correct = db.Column(db.Boolean, default=False)

    attempt = db.relationship("QuizAttempt", back_populates="answers")
    question = db.relationship("QuizQuestion")


# ---------------------------------------------------------------- 메모장
class UserMemo(db.Model):
    """회사 매뉴얼 페이지의 개인 메모장 (사용자당 1개)."""
    __tablename__ = "user_memos"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), unique=True, nullable=False)
    content = db.Column(db.Text, default="", nullable=False)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    user = db.relationship("User")


# ---------------------------------------------------------------- 온보딩 문서(매뉴얼·인수인계서·인사 매뉴얼 등)
class OnbDoc(db.Model):
    """관리자가 수정할 수 있는 온보딩 문서. 섹션(제목+본문)의 모음."""
    __tablename__ = "onb_docs"
    MANUAL, HANDOVER, HR, CUSTOM = "MANUAL", "HANDOVER", "HR", "CUSTOM"
    SYSTEM_SLUGS = ("manual", "handover")

    id = db.Column(db.Integer, primary_key=True)
    slug = db.Column(db.String(40), unique=True, nullable=False)
    title = db.Column(db.String(100), nullable=False)
    description = db.Column(db.String(300), default="")
    kind = db.Column(db.String(20), default=CUSTOM)
    is_published = db.Column(db.Boolean, default=True)
    sort_order = db.Column(db.Integer, default=0)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    sections = db.relationship("OnbSection", back_populates="doc", order_by="OnbSection.sort_order",
                               cascade="all, delete-orphan")

    @property
    def is_system(self):
        return self.slug in self.SYSTEM_SLUGS


class OnbSection(db.Model):
    __tablename__ = "onb_sections"
    id = db.Column(db.Integer, primary_key=True)
    doc_id = db.Column(db.Integer, db.ForeignKey("onb_docs.id"), nullable=False)
    sort_order = db.Column(db.Integer, default=0)
    title = db.Column(db.String(150), nullable=False)
    body = db.Column(db.Text, default="")
    block = db.Column(db.String(20), default="")  # "" | "org"(조직도 표) | "authority"(결재 권한표)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    doc = db.relationship("OnbDoc", back_populates="sections")


class UserDocMemo(db.Model):
    """온보딩 문서(회사 매뉴얼·인수인계서)별 개인 메모장. 사용자 × 문서당 1개."""
    __tablename__ = "user_doc_memos"
    __table_args__ = (db.UniqueConstraint("user_id", "doc_slug", name="uq_user_doc_memo"),)
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False)
    doc_slug = db.Column(db.String(40), nullable=False)
    content = db.Column(db.Text, default="", nullable=False)
    updated_at = db.Column(db.DateTime, default=now, onupdate=now)

    user = db.relationship("User")
