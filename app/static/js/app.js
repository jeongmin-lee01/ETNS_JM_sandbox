// 공통: CSRF, 알림 폴링, 사이드바 토글
const CSRF = document.querySelector('meta[name="csrf-token"]')?.content;

function postJSON(url, body) {
  return fetch(url, {
    method: 'POST',
    headers: { 'X-CSRFToken': CSRF, 'Content-Type': 'application/json' },
    body: body ? JSON.stringify(body) : null,
  }).then(r => r.json());
}

function escapeHtml(s) {
  return String(s ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
}

(function () {
  const toggle = document.getElementById('sidebarToggle');
  if (toggle) toggle.addEventListener('click', () => document.getElementById('sidebar').classList.toggle('show'));

  const badge = document.getElementById('notiBadge');
  const list = document.getElementById('notiList');
  if (!badge) return;

  function setCount(n) {
    badge.textContent = n;
    badge.classList.toggle('d-none', !n);
  }
  function refreshCount() {
    fetch('/api/notifications/unread-count').then(r => r.json()).then(d => setCount(d.count)).catch(() => {});
  }
  function loadList() {
    fetch('/api/notifications').then(r => r.json()).then(items => {
      if (!items.length) { list.innerHTML = '<div class="p-3 text-muted small">알림이 없습니다.</div>'; return; }
      list.innerHTML = items.map(n => `
        <a href="${n.url}" class="list-group-item list-group-item-action small ${n.is_read ? '' : 'unread'}">
          <div>${escapeHtml(n.message)}</div><div class="text-muted" style="font-size:11px">${n.created_at}</div>
        </a>`).join('');
    });
  }
  document.getElementById('notiBtn').addEventListener('show.bs.dropdown', loadList);
  document.getElementById('notiReadAll').addEventListener('click', e => {
    e.preventDefault(); e.stopPropagation();
    postJSON('/api/notifications/read-all').then(() => { setCount(0); loadList(); });
  });
  setInterval(refreshCount, 30000);  // NOTI-04: 30초 폴링
})();
