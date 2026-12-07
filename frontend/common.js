// 두 화면이 같이 쓰는 함수. 서버에서 온 글자는 모두 esc() 를 거쳐 화면에 넣는다 (요청서 안의 태그가 실행되지 않게).
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: { "Content-Type": "application/json" }, ...opts });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(typeof data.detail === "string" ? data.detail : "요청을 처리하지 못했습니다");
  return data;
}

const STATUS_CLASS = { "검토 대기": "s-wait", "검토 완료": "s-check", "제공 완료": "s-done", "보완 요청": "s-fix", "반려": "s-reject" };
const STATUS_LABEL = { "검토 완료": "담당자 확인 필요" };   // 화면에서는 할 일이 보이게 부른다
const statusBadge = (s) => `<span class="badge ${STATUS_CLASS[s] || "s-wait"}">${esc(STATUS_LABEL[s] || s)}</span>`;

const VERDICT = {
  "형식 요건 충족": { cls: "v-ok", color: "#0F7B4F", bg: "#E7F6EE", icon: "✓", desc: "형식 요건이 갖춰져 있습니다. 원본 확인 후 제공할 수 있습니다.", action: "제공 완료" },
  "보완 요청": { cls: "v-fix", color: "#B45309", bg: "#FEF3E2", icon: "!", desc: "빠지거나 맞지 않는 항목이 있어 요청 기관에 보완을 요청해야 합니다.", action: "보완 요청" },
  "거부 대상": { cls: "v-no", color: "#B42318", bg: "#FDECEC", icon: "✕", desc: "법적 근거가 없어 제공할 수 없는 요청입니다.", action: "반려" },
};
const verdictText = (v) => (v ? `<b class="${VERDICT[v].cls}">● ${esc(v)}</b>` : `<span class="muted">—</span>`);

const CHANNEL = { "전자영장 포털": ["e", "⚡"], "스캔 문서": ["s", "▤"], "전자 공문": ["m", "✉"], "직접 입력": ["s", "✎"], "법원 우편": ["p", "⚖"] };
const channelTag = (c) => { const [k, i] = CHANNEL[c] || ["s", "·"]; return `<span class="ch ${k}"><i>${i}</i>${esc(c)}</span>`; };

const reqNo = (id) => `REQ-2026-${String(id).padStart(4, "0")}`;

function dday(due, status) {
  if (!["검토 대기", "검토 완료"].includes(status)) return `<span class="muted">${esc(due.slice(5).replace("-", "."))}</span>`;
  const d = Math.round((new Date(due + "T00:00:00") - new Date(new Date().toDateString())) / 864e5);
  const cls = d < 0 ? "late" : d <= 1 ? "soon" : "ok";
  const txt = d < 0 ? `기한 ${-d}일 지남` : d === 0 ? "오늘까지" : `D-${d}`;
  return `<span class="dday ${cls}">${txt}</span><div class="sub">${esc(due.slice(5).replace("-", "."))}</div>`;
}

function toast(msg) {
  const t = document.querySelector(".toast");
  t.textContent = msg;
  t.classList.add("show");
  setTimeout(() => t.classList.remove("show"), 2600);
}

// 왼쪽 메뉴의 '담당자 확인 필요' 숫자
async function sideCount() {
  try {
    const d = await api("/api/requests");
    const n = d.counts["검토 대기"] + d.counts["검토 완료"];
    document.querySelectorAll("[data-count]").forEach((el) => { el.textContent = n; el.style.display = n ? "" : "none"; });
    document.querySelectorAll("[data-model]").forEach((el) => (el.textContent = d.model));
    return d;
  } catch (e) { return null; }
}

// 근거 유형 이름이 길어서 목록에서는 앞부분만 보여 준다 (예: "제4조 제1항 제1호 — 법원의…" → "제4조 ①1호")
const shortBasis = (b) => {
  if (!b) return `<span class="muted">—</span>`;
  const m = b.match(/제4조 제1항 제(\d)호/); if (m) return `제4조 ①${m[1]}호`;
  const n = b.match(/제4조 제6항.*?—\s*(.+)$/); if (n) return `제4조 ⑥ <span class="muted">${esc(n[1].slice(0, 10))}</span>`;
  return esc(b.length > 14 ? b.slice(0, 14) + "…" : b);
};

