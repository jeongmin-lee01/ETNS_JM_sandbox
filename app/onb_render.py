"""온보딩 문서 본문 렌더러.

관리자가 쓴 글은 HTML을 허용하지 않고(전부 이스케이프) 아래 간단한 문법만 변환한다.
  빈 줄          문단 구분          - 항목 / 1. 항목    목록 (들여쓰기 2칸 = 하위 목록)
  | a | b |      표 (두 번째 줄이 |---|---| 이면 머리글 행, 없으면 왼쪽 열이 제목)
  > 문장         안내 박스          !! 문장             주의 박스
  **굵게**       [글씨](/주소)      내부 경로 또는 http(s) 주소만 링크 가능
"""
import re

from markupsafe import Markup, escape

_LINK = re.compile(r"\[([^\]]+)\]\(((?:https?://|/(?!/))[^)\s]*)\)")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_LIST_LINE = re.compile(r"^(\s*)([-*]|\d+\.)\s+(.*)$")


def _inline(text):
    t = str(escape(text))

    def link(m):
        ext = ' target="_blank" rel="noopener"' if m.group(2).startswith("http") else ""
        return f'<a href="{m.group(2)}"{ext}>{m.group(1)}</a>'

    t = _LINK.sub(link, t)
    return _BOLD.sub(r"<strong>\1</strong>", t)


def _table(rows):
    cells = [[c.strip() for c in r.strip().strip("|").split("|")] for r in rows]
    has_head = len(cells) > 1 and all(re.fullmatch(r":?-{2,}:?", c) for c in cells[1])
    html = ['<div class="table-responsive"><table class="table table-sm table-bordered mb-3 onb-table">']
    if has_head:
        html.append('<thead class="table-light"><tr>'
                    + "".join(f"<th>{_inline(c)}</th>" for c in cells[0]) + "</tr></thead>")
        body = cells[2:]
    else:
        body = cells
    html.append("<tbody>")
    for row in body:
        if has_head:
            html.append("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>")
        else:
            html.append(f'<tr><th style="width:22%" class="table-light">{_inline(row[0])}</th>'
                        + "".join(f"<td>{_inline(c)}</td>" for c in row[1:]) + "</tr>")
    html.append("</tbody></table></div>")
    return "".join(html)


def _list(lines):
    parsed = []
    for ln in lines:
        m = _LIST_LINE.match(ln)
        parsed.append((1 if len(m.group(1)) >= 2 else 0, m.group(2)[-1] == ".", m.group(3)))
    tag = "ol" if parsed[0][1] else "ul"
    html, open_li, open_sub = [f'<{tag} class="mb-3">'], False, False
    for level, _ordered, text in parsed:
        if level == 0:
            if open_sub:
                html.append("</ul>")
                open_sub = False
            if open_li:
                html.append("</li>")
            html.append(f"<li>{_inline(text)}")
            open_li = True
        else:
            if not open_li:
                html.append("<li>")
                open_li = True
            if not open_sub:
                html.append("<ul>")
                open_sub = True
            html.append(f"<li>{_inline(text)}</li>")
    if open_sub:
        html.append("</ul>")
    if open_li:
        html.append("</li>")
    html.append(f"</{tag}>")
    return "".join(html)


def _is_special(line):
    return (line.lstrip().startswith("|") or _LIST_LINE.match(line)
            or line.startswith("> ") or line.startswith("!! "))


def onb_body(text):
    """온보딩 문서 본문(간단 문법) → 안전한 HTML."""
    lines = (text or "").replace("\r\n", "\n").split("\n")
    out, i = [], 0
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            i += 1
        elif line.lstrip().startswith("|"):
            rows = []
            while i < len(lines) and lines[i].lstrip().startswith("|"):
                rows.append(lines[i])
                i += 1
            out.append(_table(rows))
        elif _LIST_LINE.match(line):
            items = []
            while i < len(lines) and _LIST_LINE.match(lines[i]):
                items.append(lines[i])
                i += 1
            out.append(_list(items))
        elif line.startswith("> ") or line.startswith("!! "):
            warn = line.startswith("!! ")
            prefix = "!! " if warn else "> "
            buf = []
            while i < len(lines) and lines[i].startswith(prefix):
                buf.append(_inline(lines[i][len(prefix):]))
                i += 1
            cls = "alert-warning" if warn else "alert-light border"
            out.append(f'<div class="alert {cls} mb-3">' + "<br>".join(buf) + "</div>")
        else:
            buf = []
            while i < len(lines) and lines[i].strip() and not _is_special(lines[i]):
                buf.append(_inline(lines[i]))
                i += 1
            out.append('<p class="mb-3">' + "<br>".join(buf) + "</p>")
    return Markup("".join(out))
