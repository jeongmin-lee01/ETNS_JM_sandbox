// 문서 작성 화면: 동적 테이블, 합계 계산, 결재선 편집, 실시간 검증
(function () {
  const D = window.DOC;
  const form = document.getElementById('docForm');
  const TYPE_LABELS = { APPROVAL: '결재', AGREEMENT: '합의', REFERENCE: '참조' };
  const num = v => { const n = parseInt(String(v ?? '').replace(/,/g, ''), 10); return isNaN(n) ? 0 : n; };
  const fmt = n => n.toLocaleString('ko-KR');

  // ------------------------------------------------ 동적 테이블
  document.querySelectorAll('.add-row').forEach(btn => btn.addEventListener('click', () => {
    const name = btn.dataset.table;
    const tpl = document.getElementById('tpl-' + name);
    document.querySelector(`table[data-table="${name}"] tbody`).appendChild(tpl.content.cloneNode(true));
    recalc();
  }));
  form.addEventListener('click', e => {
    const del = e.target.closest('.del-row');
    if (!del) return;
    const tbody = del.closest('tbody');
    if (tbody.rows.length > 1) del.closest('tr').remove();
    else del.closest('tr').querySelectorAll('input,select').forEach(i => i.value = '');
    recalc();
  });

  function tableRows(name) {
    const t = document.querySelector(`table[data-table="${name}"]`);
    if (!t) return [];
    return [...t.tBodies[0].rows].map(tr => {
      const row = {};
      tr.querySelectorAll('[data-col]').forEach(i => row[i.dataset.col] = i.value);
      return row;
    });
  }

  function computeTotal() {
    const s = D.amountSpec || {};
    if (s.field) return num(form.elements[s.field]?.value);
    if (s.table) {
      return tableRows(s.table)
        .filter(r => Object.entries(s.where || {}).every(([k, v]) => r[k] === v))
        .reduce((acc, r) => acc + num(r[s.column]), 0);
    }
    return 0;
  }

  function recalc() {
    const items = document.getElementById('sum-items');
    if (items) {
      const rows = tableRows('items');
      const sum = rows.reduce((a, r) => a + num(r.supply) + num(r.vat), 0);
      items.innerHTML = `내역 합계 <strong>${fmt(sum)}</strong>원 <button type="button" class="btn btn-sm btn-link p-0 ms-1" id="applySum">총액에 반영</button>`;
      document.getElementById('applySum').onclick = () => { form.elements.total.value = sum; };
    }
    const lines = document.getElementById('sum-lines');
    if (lines) {
      const rows = tableRows('lines');
      const dr = rows.filter(r => r.side === '차변').reduce((a, r) => a + num(r.amount), 0);
      const cr = rows.filter(r => r.side === '대변').reduce((a, r) => a + num(r.amount), 0);
      lines.innerHTML = `차변 <strong>${fmt(dr)}</strong> / 대변 <strong>${fmt(cr)}</strong> ` +
        (dr === cr ? '<span class="text-success">일치</span>' : '<span class="text-danger">불일치</span>');
    }
  }
  form.addEventListener('input', e => { if (e.target.classList.contains('calc')) recalc(); });
  form.addEventListener('change', e => { if (e.target.classList.contains('calc')) recalc(); });
  // 공급가액 입력 시 부가세 자동 제안 (빈 칸일 때만)
  form.addEventListener('change', e => {
    if (e.target.dataset.col !== 'supply') return;
    const vat = e.target.closest('tr').querySelector('[data-col="vat"]');
    if (vat && vat.value === '' && document.querySelector('[name="evidence_type"]')?.value === '세금계산서') {
      vat.value = Math.round(num(e.target.value) * 0.1); recalc();
    }
  });
  recalc();

  // ------------------------------------------------ 결재선
  let lines = (D.lines || []).map(l => ({ ...l }));
  const listEl = document.getElementById('lineList');

  function renderLines() {
    let step = 0;
    listEl.innerHTML = lines.map((l, i) => {
      const isRef = l.line_type === 'REFERENCE';
      if (!isRef) step++;
      return `<div class="line-row ${isRef ? 'ref' : ''}">
        <span class="step">${isRef ? '참' : step}</span>
        <div class="line-info small"><strong>${escapeHtml(l.name)}</strong> ${escapeHtml(l.position)}
          ${l.duty !== '팀원' ? `<span class="badge text-bg-secondary">${escapeHtml(l.duty)}</span>` : ''}
          <br><span class="text-muted">${escapeHtml(l.department)}</span></div>
        <input type="hidden" name="line_emp" value="${l.id}">
        <select name="line_type" class="form-select form-select-sm" style="width:76px" data-i="${i}">
          ${Object.entries(TYPE_LABELS).map(([k, v]) => `<option value="${k}" ${k === l.line_type ? 'selected' : ''}>${v}</option>`).join('')}
        </select>
        <div class="btn-group-vertical btn-group-sm">
          <button type="button" class="btn btn-light py-0" data-up="${i}" title="위로"><i class="bi bi-chevron-up"></i></button>
          <button type="button" class="btn btn-light py-0" data-down="${i}" title="아래로"><i class="bi bi-chevron-down"></i></button>
        </div>
        <button type="button" class="btn btn-sm btn-link text-danger" data-del="${i}" title="삭제"><i class="bi bi-x-lg"></i></button>
      </div>`;
    }).join('') || '<div class="text-muted small py-2">결재자를 추가하거나 [추천]을 누르세요.</div>';
  }
  listEl.addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.del !== undefined) lines.splice(+b.dataset.del, 1);
    if (b.dataset.up !== undefined && +b.dataset.up > 0) { const i = +b.dataset.up; [lines[i - 1], lines[i]] = [lines[i], lines[i - 1]]; }
    if (b.dataset.down !== undefined && +b.dataset.down < lines.length - 1) { const i = +b.dataset.down; [lines[i + 1], lines[i]] = [lines[i], lines[i + 1]]; }
    renderLines();
  });
  listEl.addEventListener('change', e => {
    if (e.target.name === 'line_type') { lines[+e.target.dataset.i].line_type = e.target.value; renderLines(); }
  });
  renderLines();

  document.getElementById('btnRecommend').addEventListener('click', () => {
    const amount = computeTotal();
    fetch(`/api/approval-line/recommend?form=${D.formCode}&amount=${amount}`).then(r => r.json()).then(d => {
      lines = d.lines;
      renderLines();
      const a = d.authority;
      document.getElementById('authorityHint').textContent = a
        ? `금액 ${fmt(amount)}원 → 최종결재: ${a.final_duty}${a.agreement ? ` / 합의: ${a.agreement}` : ''}`
        : '';
    });
  });

  // 조직도 모달
  let orgLoaded = false;
  document.getElementById('orgModal').addEventListener('show.bs.modal', () => {
    if (orgLoaded) return;
    fetch('/api/org/tree').then(r => r.json()).then(tree => {
      const render = d => `<li><div class="dept"><i class="bi bi-building"></i> ${escapeHtml(d.name)}</div><ul>
        ${d.employees.map(e => `<li class="emp" data-emp='${escapeHtml(JSON.stringify({ id: e.id, name: e.name, position: e.position, duty: e.duty, department: d.name }))}'>
          <i class="bi bi-person${e.is_virtual ? '' : '-fill text-primary'}"></i> ${escapeHtml(e.name)} ${escapeHtml(e.position)}
          ${e.duty !== '팀원' ? `<span class="badge text-bg-secondary">${escapeHtml(e.duty)}</span>` : ''}</li>`).join('')}
        ${d.children.map(render).join('')}</ul></li>`;
      document.getElementById('orgTree').innerHTML = `<ul>${tree.map(render).join('')}</ul>`;
      orgLoaded = true;
    });
  });
  document.getElementById('orgTree').addEventListener('click', e => {
    const li = e.target.closest('.emp'); if (!li) return;
    const emp = JSON.parse(li.dataset.emp);
    if (lines.some(l => l.id === emp.id)) { alert('이미 결재선에 있는 사원입니다.'); return; }
    if (emp.id === D.drafterId) { alert('기안자 본인은 결재선에 추가할 수 없습니다.'); return; }
    const type = document.querySelector('input[name="addType"]:checked').value;
    lines.push({ ...emp, line_type: type });
    renderLines();
    li.classList.add('bg-success-subtle');
  });
  document.getElementById('orgSearch').addEventListener('input', e => {
    const q = e.target.value.trim();
    document.querySelectorAll('#orgTree .emp').forEach(li => li.style.display = !q || li.textContent.includes(q) ? '' : 'none');
  });

  // ------------------------------------------------ 검증 결과 표시
  function showIssues(issues) {
    document.querySelectorAll('.is-invalid,.is-warning').forEach(el => el.classList.remove('is-invalid', 'is-warning'));
    document.querySelectorAll('[data-msg]').forEach(el => el.textContent = '');
    const box = document.getElementById('issueBox');
    if (!issues.length) {
      box.className = 'alert alert-success';
      box.querySelector('ul').innerHTML = '<li class="list-unstyled">검증 통과! 오류가 없습니다.</li>';
      return;
    }
    const hasErr = issues.some(i => i.level === 'ERROR');
    box.className = 'alert ' + (hasErr ? 'alert-danger' : 'alert-warning');
    box.querySelector('ul').innerHTML = issues.map(i =>
      `<li class="${i.level}"><strong>[${i.level === 'ERROR' ? '오류' : '경고'} ${i.code}]</strong> ${escapeHtml(i.message)}</li>`).join('');
    issues.forEach(i => {
      if (!i.field) return;
      const cls = i.level === 'ERROR' ? 'is-invalid' : 'is-warning';
      const m = i.field.match(/^(\w+?)__(\w+)__(\d+)$/);
      let el;
      if (m) {
        const t = document.querySelector(`table[data-table="${m[1]}"]`);
        el = t?.tBodies[0].rows[+m[3]]?.querySelector(`[data-col="${m[2]}"]`);
      } else {
        el = document.querySelector(`[data-field="${i.field}"]`);
        const msg = document.querySelector(`[data-msg="${i.field}"]`);
        if (msg) msg.textContent = (msg.textContent ? msg.textContent + ' ' : '') + i.message;
      }
      if (el) el.classList.add(cls);
      // 계약서 조항 묶음에 테두리 강조
      const wrap = document.querySelector(`[data-wrap="${i.field}"] .clause-list`);
      if (wrap) wrap.classList.add(cls === 'is-invalid' ? 'border-danger' : 'border-warning');
    });
  }

  document.getElementById('btnValidate').addEventListener('click', () => {
    const fd = new FormData(form);
    fd.delete('attachments');
    const removed = form.querySelectorAll('.remove-att:checked').length;
    fd.append('attachment_count', D.existingAttachments - removed + document.getElementById('fileInput').files.length);
    fetch('/api/documents/validate', { method: 'POST', headers: { 'X-CSRFToken': CSRF }, body: fd })
      .then(r => r.json()).then(d => { showIssues(d.issues); window.scrollTo({ top: 0, behavior: 'smooth' }); });
  });

  if (D.issues && D.issues.length) showIssues(D.issues);
})();
