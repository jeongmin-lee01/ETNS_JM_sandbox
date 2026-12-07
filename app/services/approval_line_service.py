"""권한 매트릭스 조회 및 결재선 자동 추천."""
from ..models import ApprovalAuthority, ApprovalLine, Duty, Employee


def find_authority(form_template_id, amount):
    amount = amount or 0
    rules = (ApprovalAuthority.query.filter_by(form_template_id=form_template_id)
             .order_by(ApprovalAuthority.min_amount).all())
    for r in rules:
        if amount >= r.min_amount and (r.max_amount is None or amount < r.max_amount):
            return r
    return rules[-1] if rules else None


def _leader_of(department, duty_level):
    for emp in department.employees:
        if emp.duty.level == duty_level:
            return emp
    return None


def recommend_line(drafter, form_template_id, amount):
    """기안자 소속에서 위로 올라가며 최종 결재 직책까지 결재선을 구성한다.

    반환: [(Employee, line_type)]
    """
    authority = find_authority(form_template_id, amount)
    required_level = authority.final_duty.level if authority else Duty.query.order_by(Duty.level).first().level
    approvals = []
    dept = drafter.department
    while dept is not None:
        for emp in sorted(dept.employees, key=lambda e: e.duty.level):
            if emp.id == drafter.id or emp.duty.level <= drafter.duty.level:
                continue
            if emp.duty.level > 1 and emp.duty.level <= required_level and emp not in approvals:
                # 해당 조직의 장(팀장/본부장/대표)만 결재선에 포함
                approvals.append(emp)
        if approvals and approvals[-1].duty.level >= required_level:
            break
        dept = dept.parent

    specs = []
    agreement = None
    if authority and authority.agreement_department:
        agreement = _leader_of(authority.agreement_department, 2)
        if agreement and (agreement.id == drafter.id or agreement in approvals):
            agreement = None
    # 합의는 최종 결재자 직전에 배치
    for i, emp in enumerate(approvals):
        if agreement and i == len(approvals) - 1:
            specs.append((agreement, ApprovalLine.AGREEMENT))
        specs.append((emp, ApprovalLine.APPROVAL))
    if agreement and not approvals:
        specs.append((agreement, ApprovalLine.AGREEMENT))
    return specs, authority


def serialize_specs(specs):
    return [{
        "id": emp.id, "name": emp.name, "position": emp.position.name, "duty": emp.duty.name,
        "department": emp.department.name, "line_type": ltype,
        "type_label": ApprovalLine.TYPE_LABELS[ltype],
    } for emp, ltype in specs]


def employee_options():
    return (Employee.query.join(Employee.department).join(Employee.position)
            .order_by(Employee.department_id).all())
