// 아침열기 카드 보관함 Worker
//
// GET /api/check          접속 코드 확인 → {role: "owner" | "rc"}
// 카드는 비공개 Workers KV(CARDS)에 둔다(카드 등록 없이 쓰는 무료 저장소).
// GET /api/index          날짜별 카드 목록(cards/index.json)
// GET /api/day/YYYY-MM-DD 그날 카드 정보(cards/날짜/day.json): 카드별 제목·분야·원문 링크
// GET /api/img/YYYY-MM-DD/파일.png  카드 이미지
// 승현님 전용(owner 코드만): 아침열기 글로 만든 영업 방향 카드(전속·GA) — KV의 owner/ 아래
// GET /api/owner/index · /api/owner/day/날짜 · /api/owner/img/날짜/파일.png
// 승현님 전용 영업방향 칼럼(주제별, 근거 기사 포함) — KV의 owner/columns/all.json 한 칸
// GET  /api/owner/archive          아침열기 카드 보관함(날짜순 글 카드) {updated, days:[...]} — KV owner/archive/all.json
// GET  /api/owner/columns          칼럼 전체 {updated, columns:[...], inbox:[...]}
// GET  /api/owner/yakgwan          자료실 약관 표 {product, updated, riders:[...], s8:[...], s5:[...]} (약관 원문은 리포에 없고 여기에만)
// POST /api/owner/yakgwan/import   약관 표 파일 넣기(통째로 바꿈)
// POST /api/owner/columns/import   칼럼 묶음 파일 넣기 {columns:[...]} — 같은 id는 바꾸고 나머지는 둔다
//
// 접속 코드 없이 되는 것(사이트 주소에서 온 요청만):
// GET  /api/push/key      앱 아침 알림 공개 키
// POST /api/push/sub      알림 받기 등록 {endpoint, keys} · POST /api/push/unsub 해제
// POST /api/hit           익명 조회 수 {k: "open"} 또는 {k: "click", link, title, cat} — 누가 봤는지는 저장 안 함
// 승현님 코드로만:
// POST /api/push/send     {title, body, url, offset} → 구독자에게 알림(한 번에 40명씩, next로 이어서)
// GET  /api/stats?from=&to=  기간별 기사 조회 수·앱 연 기기 수·알림 구독자 수
//
// 모든 /api/ 요청(위 '코드 없이' 빼고)은 헤더 X-Card-Code에 접속 코드가 있어야 한다.
// OWNER_CODE = 승현님 코드, RC_CODE = RC 공용 코드(비워 두면 RC 접속 꺼짐).
// 코드를 바꾸면(비밀값 다시 넣기) 예전 코드로 들어오던 사람은 바로 막힌다.
import { sendWebPush, validSubscription, b64u } from "./push.js";
export { Hub } from "./hub.js";

const PUSH_SUBJECT = "https://exodusy5351-lgtm.github.io/morning_briefing/";
const PUSH_BATCH = 40;   // 무료 Worker는 요청 하나에서 바깥 호출 50번까지 → 40명씩 나눠 보냄

const DATE_RE = /^\d{4}-\d{2}-\d{2}$/;
const FILE_RE = /^[0-9A-Za-z_-]{1,40}\.png$/;

function corsHeaders(req, env) {
  const origin = req.headers.get("Origin") || "";
  const allowed = (env.ALLOWED_ORIGINS || "").split(",").map(s => s.trim()).filter(Boolean);
  const h = {
    "Access-Control-Allow-Methods": "GET, POST, OPTIONS",
    "Access-Control-Allow-Headers": "X-Card-Code, Content-Type",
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

function kstToday() {
  return new Date(Date.now() + 9 * 3600 * 1000).toISOString().slice(0, 10);
}

function hub(env) {
  return env.HUB.get(env.HUB.idFromName("hub"));
}

async function hubCall(env, path, body) {
  const sep = path.includes("?") ? "&" : "?";
  const init = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
  const r = await hub(env).fetch(`https://hub${path}${sep}today=${kstToday()}`, init);
  return r.json();
}

async function sha(text) {
  return b64u(await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text))).slice(0, 32);
}

function fromSite(req, env) {
  const origin = req.headers.get("Origin") || "";
  return (env.ALLOWED_ORIGINS || "").split(",").map(s => s.trim()).filter(Boolean).includes(origin);
}

async function readBody(req, max = 4000) {
  const text = await req.text();
  if (text.length > max) return null;
  try { return JSON.parse(text); } catch (e) { return null; }
}

function kvJson(obj, cors) {
  return new Response(obj, { headers: { "Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", ...cors } });
}

// 카드 보관함 읽기(뉴스 카드: cards/, 승현님 전용 아침열기 카드: owner/cards/)
async function cardRoute(path, prefix, env, cors) {
  if (path === "/index") {
    const obj = await env.CARDS.get(`${prefix}index.json`, "arrayBuffer");
    return obj ? kvJson(obj, cors) : json({ days: [] }, 200, cors);
  }
  let m = path.match(/^\/day\/([^/]+)$/);
  if (m) {
    if (!DATE_RE.test(m[1])) return json({ error: "date" }, 400, cors);
    const obj = await env.CARDS.get(`${prefix}${m[1]}/day.json`, "arrayBuffer");
    return obj ? kvJson(obj, cors) : json({ error: "none" }, 404, cors);
  }
  m = path.match(/^\/img\/([^/]+)\/([^/]+)$/);
  if (m) {
    if (!DATE_RE.test(m[1]) || !FILE_RE.test(m[2])) return json({ error: "file" }, 400, cors);
    const obj = await env.CARDS.get(`${prefix}${m[1]}/${m[2]}`, "arrayBuffer");
    if (!obj) return json({ error: "none" }, 404, cors);
    // 기기 안에서만 하루 보관(공용 캐시 금지)
    return new Response(obj, { headers: { "Content-Type": "image/png", "Cache-Control": "private, max-age=86400", ...cors } });
  }
  return null;
}

// ---- 영업방향 칼럼 ----
const COLUMNS_KEY = "owner/columns/all.json";
const COL_ID_RE = /^[a-z0-9_-]{1,40}$/;
const COLUMNS_MAX = 2_000_000;   // 칼럼 묶음 파일 최대 크기(글자 수)

function validColumn(c) {
  return c && typeof c === "object" && COL_ID_RE.test(c.id || "") && typeof c.title === "string" && c.title.length <= 200
    && Array.isArray(c.sections) && c.sections.length <= 60;
}

async function columnsRoute(path, req, env, cors) {
  if (path === "/columns" && req.method === "GET") {
    const obj = await env.CARDS.get(COLUMNS_KEY, "arrayBuffer");
    return obj ? kvJson(obj, cors) : json({ columns: [], inbox: [] }, 200, cors);
  }
  if (path === "/columns/import" && req.method === "POST") {
    const body = await readBody(req, COLUMNS_MAX);
    const cols = body && Array.isArray(body.columns) ? body.columns : null;
    if (!cols || !cols.length || cols.length > 200 || !cols.every(validColumn)) return json({ error: "columns" }, 400, cors);
    let cur = { columns: [], inbox: [] };
    const old = await env.CARDS.get(COLUMNS_KEY, "text");
    if (old) { try { cur = JSON.parse(old) || cur; } catch (e) { /* 깨진 값이면 새로 */ } }
    const byId = new Map((cur.columns || []).map(c => [c.id, c]));
    for (const c of cols) byId.set(c.id, c);
    const next = { ...cur, updated: new Date().toISOString(), columns: [...byId.values()], inbox: cur.inbox || [] };
    await env.CARDS.put(COLUMNS_KEY, JSON.stringify(next));
    return json({ ok: true, count: next.columns.length, imported: cols.length }, 200, cors);
  }
  return null;
}

// ---- 자료실: 약관 표(승현님 전용) ----
// 약관 원문·요약은 공개 리포에 두지 않고 KV owner/yakgwan/ 한 칸에만 둔다.
const YAK_KEY = "owner/yakgwan/current.json";
const YAK_MAX = 4_000_000;   // 약관 표 파일 최대 크기(글자 수)
const YAK_NO_RE = /^[0-9A-Za-z\-]{1,20}$/;

function validYak(b) {
  if (!b || typeof b !== "object" || typeof b.product !== "string" || b.product.length > 200) return false;
  const { riders, s8, s5 } = b;
  if (!Array.isArray(riders) || !riders.length || riders.length > 3000) return false;
  if (!Array.isArray(s8) || s8.length > 5000 || !Array.isArray(s5) || s5.length > 2000) return false;
  return riders.every(r => r && YAK_NO_RE.test(r.no || "") && typeof r.name === "string" && r.name.length <= 300 && Array.isArray(r.tbl || []));
}

async function yakRoute(path, req, env, cors) {
  if (path === "/yakgwan" && req.method === "GET") {
    const obj = await env.CARDS.get(YAK_KEY, "arrayBuffer");
    return obj ? kvJson(obj, cors) : json({ product: "", riders: [], s8: [], s5: [] }, 200, cors);
  }
  if (path === "/yakgwan/import" && req.method === "POST") {
    const body = await readBody(req, YAK_MAX);
    if (!validYak(body)) return json({ error: "yakgwan" }, 400, cors);
    const next = { product: body.product, updated: new Date().toISOString(), riders: body.riders, s8: body.s8, s5: body.s5 };
    await env.CARDS.put(YAK_KEY, JSON.stringify(next));
    return json({ ok: true, riders: next.riders.length, s8: next.s8.length, s5: next.s5.length }, 200, cors);
  }
  return null;
}

async function pushSend(body, env, cors) {
  const title = String(body.title || "아침열기 News").slice(0, 60);
  const text = String(body.body || "").slice(0, 160);
  const url = /^https:\/\/exodusy5351-lgtm\.github\.io\//.test(body.url || "") ? body.url : PUSH_SUBJECT;
  const offset = Math.max(0, +body.offset || 0);
  // 아침 알림은 하루 한 번: 예약 실행이 늦어 여러 번 돌아도 첫 번만 보낸다
  if (DATE_RE.test(body.day || "") && offset === 0) {
    const m = await hubCall(env, "/mark", { k: "push_day", v: body.day });
    if (m.already) return json({ skipped: true, sent: 0, failed: 0, gone: 0, total: 0, next: null }, 200, cors);
  }
  const vapid = await hubCall(env, "/vapid");
  const { subs, total } = await hubCall(env, `/subs?offset=${offset}&limit=${PUSH_BATCH}`);
  let sent = 0, failed = 0;
  const gone = [];
  await Promise.all(subs.map(async (s) => {
    try {
      const r = await sendWebPush(s, { title, body: text, url, tag: "achim-" + kstToday() }, vapid, PUSH_SUBJECT);
      if (r.ok) sent++; else if (r.gone) gone.push(s.id); else failed++;
    } catch (e) { failed++; }
  }));
  if (gone.length) await hubCall(env, "/gone", { ids: gone });
  // 지워진 구독만큼 뒤 순번이 당겨지므로 다음 시작점은 '보낸 수 - 지운 수'만큼 이동
  const next = offset + subs.length - gone.length;
  return json({ sent, failed, gone: gone.length, total, next: subs.length < PUSH_BATCH ? null : next }, 200, cors);
}

export default {
  async fetch(req, env) {
    const cors = corsHeaders(req, env);
    if (req.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });

    const url = new URL(req.url);
    const path = url.pathname.replace(/\/+$/, "");
    if (!path.startsWith("/api/")) return json({ ok: true, name: "achim-cards" }, 200, cors);

    // ---- 코드 없이 되는 것: 사이트에서 온 요청만 ----
    if (path === "/api/push/key" && req.method === "GET") {
      const v = await hubCall(env, "/vapid");
      return json({ publicKey: v.publicKey }, 200, { ...cors, "Cache-Control": "public, max-age=3600" });
    }
    if ((path === "/api/push/sub" || path === "/api/push/unsub" || path === "/api/hit") && req.method === "POST") {
      if (!fromSite(req, env)) return json({ error: "origin" }, 403, cors);
      const body = await readBody(req);
      if (!body) return json({ error: "body" }, 400, cors);
      if (path === "/api/hit") {
        if (body.k === "open") await hubCall(env, "/hit", { k: "open" });
        else if (body.k === "click" && /^https?:\/\/\S{4,600}$/.test(body.link || "")) {
          await hubCall(env, "/hit", { k: "click", link: body.link, title: String(body.title || "").slice(0, 120), cat: String(body.cat || "").slice(0, 30) });
        } else return json({ error: "hit" }, 400, cors);
        return new Response(null, { status: 204, headers: cors });
      }
      const sub = validSubscription(body.sub || body);
      if (!sub) return json({ error: "sub" }, 400, cors);
      const id = await sha(sub.endpoint);
      if (path === "/api/push/unsub") { await hubCall(env, "/unsub", { id }); return json({ ok: true }, 200, cors); }
      const r = await hubCall(env, "/sub", { id, sub });
      return json({ ok: r.ok }, r.ok ? 200 : 507, cors);
    }

    // ---- 여기부터 접속 코드 필요 ----
    const role = roleFor(req.headers.get("X-Card-Code") || "", env);
    if (!role) {
      await new Promise(r => setTimeout(r, 600));   // 코드 맞히기 시도를 느리게
      return json({ error: "code" }, 401, cors);
    }

    if (path === "/api/check") return json({ role }, 200, cors);

    if (path.startsWith("/api/owner/") || path === "/api/push/send" || path === "/api/stats") {
      if (role !== "owner") return json({ error: "owner" }, 403, cors);
      if (path === "/api/push/send" && req.method === "POST") return pushSend((await readBody(req)) || {}, env, cors);
      if (path === "/api/stats") {
        const from = url.searchParams.get("from") || kstToday(), to = url.searchParams.get("to") || kstToday();
        if (!DATE_RE.test(from) || !DATE_RE.test(to)) return json({ error: "date" }, 400, cors);
        return json(await hubCall(env, `/stats?from=${from}&to=${to}`), 200, cors);
      }
      const sub = path.slice("/api/owner".length);
      if (sub === "/archive" && req.method === "GET") {
        const obj = await env.CARDS.get("owner/archive/all.json", "arrayBuffer");
        return obj ? kvJson(obj, cors) : json({ days: [] }, 200, cors);
      }
      if (sub === "/columns" || sub.startsWith("/columns/")) {
        const c = await columnsRoute(sub, req, env, cors);
        return c || json({ error: "path" }, 404, cors);
      }
      if (sub === "/yakgwan" || sub.startsWith("/yakgwan/")) {
        const y = await yakRoute(sub, req, env, cors);
        return y || json({ error: "path" }, 404, cors);
      }
      // 자료실 '승현님만' 칸(담보 공부 카드, 준법 확인 전) — 2027-01-01 승현님 '승현님만 먼저'
      if (sub.startsWith("/library/")) {
        const l = await cardRoute(sub.slice("/library".length), "owner/library/", env, cors);
        return l || json({ error: "path" }, 404, cors);
      }
      const r = await cardRoute(sub, "owner/cards/", env, cors);
      return r || json({ error: "path" }, 404, cors);
    }

    if (req.method !== "GET") return json({ error: "method" }, 405, cors);
    const r = await cardRoute(path.slice("/api".length), "cards/", env, cors);
    return r || json({ error: "path" }, 404, cors);
  },
};
