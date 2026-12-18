// 아침열기 카드 보관함 Worker
//
// GET /api/check          접속 코드 확인 → {role: "owner" | "rc"}
// 카드는 비공개 Workers KV(CARDS)에 둔다(카드 등록 없이 쓰는 무료 저장소).
// GET /api/index          날짜별 카드 목록(cards/index.json)
// GET /api/day/YYYY-MM-DD 그날 카드 정보(cards/날짜/day.json): 카드별 제목·분야·원문 링크
// GET /api/img/YYYY-MM-DD/파일.png  카드 이미지
//
// 모든 요청은 헤더 X-Card-Code에 접속 코드가 있어야 한다.
// OWNER_CODE = 승현님 코드, RC_CODE = RC 공용 코드(비워 두면 RC 접속 꺼짐).
// 코드를 바꾸면(비밀값 다시 넣기) 예전 코드로 들어오던 사람은 바로 막힌다.

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const FILE_RE = /^[0-9A-Za-z_-]{1,40}\.png$/;

function corsHeaders(req, env) {
  const origin = req.headers.get("Origin") || "";
  const allowed = (env.ALLOWED_ORIGINS || "").split(",").map(s => s.trim()).filter(Boolean);
  const h = {
    "Access-Control-Allow-Methods": "GET, OPTIONS",
    "Access-Control-Allow-Headers": "X-Card-Code",
    "Access-Control-Max-Age": "86400",
    "Vary": "Origin",
  };
  if (allowed.includes(origin)) h["Access-Control-Allow-Origin"] = origin;
  return h;
}

function json(body, status, cors) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...cors },
  });
}

// 길이가 같을 때 끝까지 비교(시간 차이로 코드가 새지 않게)
function sameText(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || !b) return false;
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  let diff = x.length ^ y.length;
  for (let i = 0; i < Math.max(x.length, y.length); i++) diff |= (x[i] || 0) ^ (y[i] || 0);
  return diff === 0;
}

export function roleFor(code, env) {
  if (sameText(code, env.OWNER_CODE)) return "owner";
  if (env.RC_CODE && sameText(code, env.RC_CODE)) return "rc";
  return null;
}

export default {
  async fetch(req, env) {
    const cors = corsHeaders(req, env);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    if (req.method !== "GET") return json({ error: "method" }, 405, cors);

    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, "");
    if (!path.startsWith("/api/")) return json({ ok: true, name: "achim-cards" }, 200, cors);

    const role = roleFor(req.headers.get("X-Card-Code") || "", env);
    if (!role) {
      await new Promise(r => setTimeout(r, 600));   // 코드 맞히기 시도를 느리게
      return json({ error: "code" }, 401, cors);
    }

    if (path === "/api/check") return json({ role }, 200, cors);

    if (path === "/api/index") {
      const obj = await env.CARDS.get("cards/index.json", "arrayBuffer");
      if (!obj) return json({ days: [] }, 200, cors);
      return new Response(obj, { headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...cors } });
    }

    let m = path.match(/^\/api\/day\/([^/]+)$/);
    if (m) {
      if (!DATE_RE.test(m[1])) return json({ error: "date" }, 400, cors);
      const obj = await env.CARDS.get(`cards/${m[1]}/day.json`, "arrayBuffer");
      if (!obj) return json({ error: "none" }, 404, cors);
      return new Response(obj, { headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...cors } });
    }

    m = path.match(/^\/api\/img\/([^/]+)\/([^/]+)$/);
    if (m) {
      if (!DATE_RE.test(m[1]) || !FILE_RE.test(m[2])) return json({ error: "file" }, 400, cors);
      const obj = await env.CARDS.get(`cards/${m[1]}/${m[2]}`, "arrayBuffer");
      if (!obj) return json({ error: "none" }, 404, cors);
      // 기기 안에서만 하루 보관(공용 캐시 금지)
      return new Response(obj, { headers: { "Content-Type": "image/png", "Cache-Control": "private, max-age=86400", ...cors } });
    }

    return json({ error: "path" }, 404, cors);
  },
};
