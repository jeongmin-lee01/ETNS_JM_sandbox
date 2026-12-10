"""QUIZ-03: AI 문제 생성 서비스.

Anthropic Claude를 Tool use로 호출해 4지선다 문항을 안정적으로 받는다.
`ANTHROPIC_API_KEY`가 설정되어 있지 않거나 SDK가 없으면 룰 기반 폴백으로 넘어간다
(데모 환경에서 "AI 없이도 동작"을 보장).

반환 형식:
    {
      "source": "AI" | "FALLBACK",
      "model": "claude-...",      # AI일 때만
      "questions": [{"question", "choices":[4], "correct_index", "explanation"}]
    }
"""
import json
import os
import random

DEFAULT_MODEL = "claude-sonnet-4-6"

# Tool use 스키마: 모델이 이 schema를 따라 JSON으로 응답
QUIZ_TOOL = {
    "name": "create_quiz_questions",
    "description": "매뉴얼 내용을 바탕으로 4지선다 객관식 문항을 생성해 저장한다.",
    "input_schema": {
        "type": "object",
        "properties": {
            "questions": {
                "type": "array",
                "description": "생성된 문항 목록",
                "items": {
                    "type": "object",
                    "properties": {
                        "question": {"type": "string", "description": "문제 지문(한국어)"},
                        "choices": {
                            "type": "array", "minItems": 4, "maxItems": 4,
                            "items": {"type": "string"},
                            "description": "4개의 보기(한국어)",
                        },
                        "correct_index": {
                            "type": "integer", "minimum": 0, "maximum": 3,
                            "description": "정답 보기의 0-based 인덱스 (0~3)",
                        },
                        "explanation": {
                            "type": "string",
                            "description": "정답 근거를 매뉴얼에서 인용한 1~2문장 해설",
                        },
                    },
                    "required": ["question", "choices", "correct_index", "explanation"],
                },
            }
        },
        "required": ["questions"],
    },
}


def generate(manual_text, topic, difficulty, count):
    """퀴즈 문항 생성. Anthropic 우선, 실패/키 없으면 폴백."""
    api_key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if api_key:
        try:
            return _generate_with_anthropic(api_key, manual_text, topic, difficulty, count)
        except Exception as e:  # noqa: BLE001 — 데모 안정성 우선
            # 운영이면 로깅/모니터링 추가. 여기서는 폴백으로 넘어간다.
            print(f"[ai_quiz] Anthropic 호출 실패 → 폴백: {e}")
    return _generate_fallback(topic, difficulty, count)


# ======================================================================
# Anthropic Claude 경로
# ======================================================================
def _generate_with_anthropic(api_key, manual_text, topic, difficulty, count):
    """실제 LLM 호출. anthropic SDK 필요."""
    import anthropic
    client = anthropic.Anthropic(api_key=api_key)

    # 매뉴얼 본문은 자주 재사용되므로 prompt cache로 TTL 5분간 유지
    system_blocks = [
        {
            "type": "text",
            "text": (
                "당신은 신규 입사자를 위한 회사 매뉴얼 이해도 평가 문제를 "
                "만드는 사내 교육 담당자입니다. 반드시 한국어로, 4지선다 객관식으로, "
                "제공된 매뉴얼에 근거한 문항만 만드세요. "
                "함정 보기는 매뉴얼 내용을 조금씩 변형해 그럴듯하게 만들되, "
                "정답은 반드시 매뉴얼에 명시된 사실이어야 합니다."
            ),
        },
        {
            "type": "text",
            "text": f"=== 회사 매뉴얼 본문 ===\n{manual_text}",
            "cache_control": {"type": "ephemeral"},
        },
    ]

    user_prompt = (
        f"위 매뉴얼을 바탕으로 '{topic or '매뉴얼 전반'}' 주제의 "
        f"{difficulty} 난이도 문항을 **정확히 {count}개** 생성하세요. "
        f"각 문항은 매뉴얼 본문의 특정 문단에 근거해야 하며, "
        f"해설에는 '매뉴얼에 따르면 ~'처럼 근거를 명시하세요. "
        f"반드시 create_quiz_questions 도구를 호출해 결과를 반환하세요."
    )

    resp = client.messages.create(
        model=DEFAULT_MODEL,
        max_tokens=4096,
        system=system_blocks,
        tools=[QUIZ_TOOL],
        tool_choice={"type": "tool", "name": "create_quiz_questions"},
        messages=[{"role": "user", "content": user_prompt}],
    )

    # tool_use 블록에서 input 추출
    questions = None
    for block in resp.content:
        if block.type == "tool_use" and block.name == "create_quiz_questions":
            questions = block.input.get("questions", [])
            break
    if not questions:
        raise RuntimeError("도구 호출 결과가 비어 있습니다.")

    # 검증: 4개 보기, correct_index 0~3
    cleaned = []
    for q in questions:
        choices = q.get("choices") or []
        if len(choices) != 4:
            continue
        ci = int(q.get("correct_index", 0))
        if not 0 <= ci <= 3:
            ci = 0
        cleaned.append({
            "question": (q.get("question") or "").strip(),
            "choices": [str(c).strip() for c in choices],
            "correct_index": ci,
            "explanation": (q.get("explanation") or "").strip(),
        })
    if not cleaned:
        raise RuntimeError("유효한 문항이 하나도 반환되지 않았습니다.")

    return {"source": "AI", "model": DEFAULT_MODEL, "questions": cleaned[:count]}


# ======================================================================
# 폴백: 룰 기반 문항 풀 (API 키 없을 때 데모 안정성)
# ======================================================================
_FALLBACK_BANK = [
    {"topic": "조직",
     "question": "이트너스(주)의 '총무팀(GA)'은 어떤 역할을 겸임합니까?",
     "choices": ["재무 역할", "법무 역할", "영업 지원 역할", "인사 역할"],
     "correct_index": 1,
     "explanation": "매뉴얼에 따르면 법무 역할은 총무팀(GA)이 겸임하며, 모든 계약서는 총무팀 합의를 거쳐야 합니다."},
    {"topic": "조직",
     "question": "이트너스(주)의 본부 구성으로 올바른 것은?",
     "choices": ["경영지원·영업·기술 3본부", "경영지원·마케팅·개발 3본부",
                 "영업·기술·법무 3본부", "인사·영업·기술 3본부"],
     "correct_index": 0,
     "explanation": "회사 소개 섹션에 3본부(경영지원·영업·기술), 전체 40명 규모로 명시되어 있습니다."},
    {"topic": "결재권한",
     "question": "500만원 이상 품의서의 합의 부서는 어디입니까?",
     "choices": ["인사팀", "총무팀", "재무팀", "합의 불필요"],
     "correct_index": 2,
     "explanation": "결재 권한 매트릭스에 따르면 500만원 이상 품의서는 본부장 결재 + 재무팀 합의가 필요합니다."},
    {"topic": "결재권한",
     "question": "1,000만원 미만 지출결의서의 최종 결재자는 누구입니까?",
     "choices": ["팀장", "본부장", "대표", "재무팀"],
     "correct_index": 0,
     "explanation": "매뉴얼 ④ 권한 매트릭스에 따르면 100만원 미만은 팀장, 1,000만원 미만은 본부장… 식으로 구간이 설정됩니다."},
    {"topic": "계정과목",
     "question": "팀 회식비는 어떤 계정과목으로 처리합니까?",
     "choices": ["접대비", "복리후생비", "회의비", "소모품비"],
     "correct_index": 1,
     "explanation": "매뉴얼 ⑤ 계정과목 가이드: 회식·간식·경조·야근식대는 복리후생비 계정입니다."},
    {"topic": "계정과목",
     "question": "거래처 식사 비용은 어떤 계정과목으로 처리합니까?",
     "choices": ["복리후생비", "접대비", "회의비", "여비교통비"],
     "correct_index": 1,
     "explanation": "매뉴얼에 따르면 거래처 식사·선물은 접대비이며 참석자·목적을 비고에 기재해야 합니다."},
    {"topic": "증빙",
     "question": "3만원을 초과하는 지출의 적격증빙은 무엇입니까?",
     "choices": ["간이영수증", "세금계산서·카드영수증·현금영수증",
                 "구두 보고", "입금 메모"],
     "correct_index": 1,
     "explanation": "3만원 초과 지출은 세금계산서·카드영수증·현금영수증 중 하나가 필요합니다."},
    {"topic": "복리후생",
     "question": "경조금 신청 시 필요한 서류는 무엇입니까?",
     "choices": ["재학증명서", "진료내역서", "청첩장/증명서 등 증빙", "세금계산서"],
     "correct_index": 2,
     "explanation": "복리후생 규정에 따르면 경조금은 청첩장·증명서 등 증빙 첨부가 필요합니다."},
    {"topic": "계약서",
     "question": "모든 계약서는 어느 팀의 합의가 필요합니까?",
     "choices": ["인사팀", "재무팀", "총무팀(법무 역할)", "영업팀"],
     "correct_index": 2,
     "explanation": "계약서 작성 원칙: 모든 계약서는 총무팀(법무 역할) 합의를 거쳐야 하며, 근로계약서는 인사팀 합의도 추가로 필요합니다."},
    {"topic": "계약서",
     "question": "NDA의 비밀유지 유효기간 권장 상한은 몇 개월입니까?",
     "choices": ["12개월(1년)", "60개월(5년)", "120개월(10년)", "영구"],
     "correct_index": 1,
     "explanation": "NDA는 통상 5년(60개월) 이내로 유효기간을 둡니다. '영구 비밀유지'는 통상 무효 판정입니다."},
    {"topic": "계약서",
     "question": "근로계약서 작성 시 수습기간의 권장 상한은 얼마입니까?",
     "choices": ["1개월", "3개월", "6개월", "12개월"],
     "correct_index": 1,
     "explanation": "근로기준법상 수습기간은 통상 3개월 이내가 적정합니다."},
    {"topic": "프로세스",
     "question": "반려된 문서를 다시 올리는 과정의 올바른 명칭은?",
     "choices": ["이관", "회수", "재상신", "참조"],
     "correct_index": 2,
     "explanation": "반려된 문서는 재상신으로 수정 후 다시 올릴 수 있으며, 원문서와 버전 이력으로 연결됩니다."},
    {"topic": "프로세스",
     "question": "결재자가 상위 결재자의 동의 없이 최종 승인할 수 있는 결재 방식은?",
     "choices": ["합의", "참조", "전결", "회수"],
     "correct_index": 2,
     "explanation": "전결은 위임받은 결재권자가 최종 결재하여 상위 결재를 생략하는 것입니다."},
]


def _generate_fallback(topic, difficulty, count):
    """키워드로 주제를 필터링한 뒤 섞어서 count만큼 추출."""
    pool = list(_FALLBACK_BANK)
    if topic:
        kw = topic.strip()
        # 주제 키워드가 "조직"/"결재"/"계약" 등일 때 포함 필터
        filtered = [q for q in pool if kw in q["topic"] or kw in q["question"]]
        if filtered:
            pool = filtered
    random.shuffle(pool)
    out = [{k: v for k, v in q.items() if k != "topic"} for q in pool[:count]]
    while len(out) < count and pool:
        # 부족하면 순환해서 채움(데모라 OK)
        out.append({k: v for k, v in random.choice(pool).items() if k != "topic"})
    return {"source": "FALLBACK", "model": "", "questions": out[:count]}


# ======================================================================
# 매뉴얼 본문 추출: 온보딩 매뉴얼의 핵심 텍스트를 하나의 문자열로 조립
# ======================================================================
def build_manual_text():
    """온보딩 매뉴얼의 사실 데이터를 LLM 입력용 텍스트로 정리한다."""
    from ..models import ApprovalAuthority, Department, FormTemplate
    lines = ["# 이트너스(주) 회사 매뉴얼 요약"]

    # 조직
    lines.append("\n## 조직 구조")
    lines.append("- 3본부: 경영지원본부(MGT) · 영업본부(SAL) · 기술본부(TEC)")
    lines.append("- 경영지원본부 산하: 인사팀(HR) · 재무팀(FIN) · 총무팀(GA)")
    lines.append("- 영업본부 산하: 영업1팀(SAL1) · 영업2팀(SAL2)")
    lines.append("- 기술본부 산하: 개발팀(DEV) · 기획팀(PLN)")
    lines.append("- 법무 역할은 총무팀(GA)이 겸임. 모든 계약서는 총무팀 합의 필수.")
    lines.append("- 인사 관련 결재(근로계약·경조·학자금·의료비)는 인사팀(HR) 합의 필요.")

    # 전자결재 프로세스
    lines.append("\n## 전자결재 기본 규정")
    lines.append("- 흐름: 기안 → 상신 → 결재 → 완료. 상신 시점에 자동 검증.")
    lines.append("- 결재선은 하위 → 상위 순으로. 본인은 결재자 지정 불가.")
    lines.append("- 합의: 특정 부서(재무·인사·총무) 동의. 부동의 시 반려와 동일 처리.")
    lines.append("- 참조: 결재 권한 없이 열람만 가능.")
    lines.append("- 반려된 문서는 재상신으로 수정 후 재제출. 버전 이력 유지.")
    lines.append("- 결재 진행 전이면 기안자가 직접 회수 가능.")
    lines.append("- 전결: 위임받은 결재권자가 최종 승인하여 상위 결재 생략.")

    # 결재 권한 매트릭스
    lines.append("\n## 결재 권한 매트릭스")
    auths = (ApprovalAuthority.query.join(ApprovalAuthority.form_template)
             .order_by(FormTemplate.id, ApprovalAuthority.min_amount).all())
    by_form = {}
    for a in auths:
        by_form.setdefault(a.form_template.name, []).append(a)
    for form_name, rows in by_form.items():
        lines.append(f"- {form_name}")
        for a in rows:
            rng = (f"{a.min_amount:,}원 ~ "
                   + (f"{a.max_amount - 1:,}원 이하" if a.max_amount else "상한 없음"))
            agr = a.agreement_department.name if a.agreement_department else "합의 불필요"
            lines.append(f"  · {rng}: 최종 결재자 {a.final_duty.name} / 합의 {agr}")

    # 계정과목
    lines.append("\n## 계정과목 가이드")
    lines.append("- 복리후생비: 회식·간식·경조·야근식대·워크숍")
    lines.append("- 접대비: 거래처 식사·선물 (참석자·목적 비고 필수)")
    lines.append("- 여비교통비: 택시·KTX·출장 숙박·항공·주유")
    lines.append("- 회의비: 사내/외부 회의 다과·미팅")
    lines.append("- 소모품비: 토너·사무용품·복사용지")
    lines.append("- 비품: 노트북·모니터·의자 등 자산성 물품")
    lines.append("- 교육훈련비: 교육·세미나·강의·연수")
    lines.append("- 3만원 초과 지출은 적격증빙(세금계산서·카드영수증·현금영수증) 필수.")
    lines.append("  간이영수증은 상신은 가능하나 결재자 반려 가능.")

    # 복리후생
    lines.append("\n## 복리후생 규정")
    lines.append("- 경조금: 결혼·출산·장례·회갑·기타. 청첩장/증명서 증빙 첨부.")
    lines.append("- 의료비: 본인·배우자·자녀·부모 외래/입원/약제. 영수증·진료내역서 필요.")
    lines.append("- 학자금: 본인·자녀(초·중·고·대·대학원). 재학증명서·납입증명서.")

    # 계약서
    lines.append("\n## 계약서 작성 원칙")
    lines.append("- 필수 조항 누락 시 상신 차단. 독소 조항(경업금지 3년, 영구 비밀유지, 무한 위약벌 등) 선택 시 경고.")
    lines.append("- 근로계약서: 최저임금 연 2,515,524원 이상, 수습기간은 통상 3개월 이내.")
    lines.append("- NDA: 비밀유지 유효기간은 통상 5년(60개월) 이내. '영구 비밀유지'는 통상 무효.")
    lines.append("- 모든 계약서는 총무팀(법무) 합의 필요. 근로계약서는 인사팀 합의 추가.")

    return "\n".join(lines)
