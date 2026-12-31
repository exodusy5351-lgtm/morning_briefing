// 실행: node worker/test/worker.test.mjs "$PWD/worker/src" /tmp/push.json && python worker/test/check_push.py /tmp/push.json (http_ece 필요)
// 워커 시험: 가짜 KV·Durable Object(node:sqlite)로 경로·권한·푸시 암호화 확인
import { DatabaseSync } from "node:sqlite";
import { writeFileSync } from "node:fs";
const dir = process.argv[2];
const { default: worker, Hub } = await import(dir + "/index.js");
const push = await import(dir + "/push.js");

const db = new DatabaseSync(":memory:");
const sql = { exec(q, ...b) { const st = db.prepare(q); const isSel = /^\s*select/i.test(q); const rows = isSel ? st.all(...b) : (st.run(...b), []); return { toArray: () => rows }; } };
const hubObj = new Hub({ storage: { sql } });
const kvStore = new Map();
const env = {
  OWNER_CODE: "owner-123456", RC_CODE: "rc-654321", ALLOWED_ORIGINS: "https://exodusy5351-lgtm.github.io",
  CARDS: {
    async get(k, t) { const v = kvStore.get(k); if (v === undefined) return null; return t === "text" ? (typeof v === "string" ? v : new TextDecoder().decode(v)) : (typeof v === "string" ? new TextEncoder().encode(v).buffer : v); },
    async put(k, v) { kvStore.set(k, v); },
  },
  HUB: { idFromName: () => "x", get: () => ({ fetch: (u, init) => hubObj.fetch(new Request(u, init)) }) },
};
kvStore.set("cards/index.json", new TextEncoder().encode('{"days":[1]}').buffer);
kvStore.set("owner/cards/index.json", new TextEncoder().encode('{"days":[2]}').buffer);
kvStore.set("owner/cards/2026-12-19/00_cover.png", new Uint8Array([1,2,3]).buffer);
kvStore.set("owner/library/index.json", new TextEncoder().encode('{"days":[3]}').buffer);
kvStore.set("owner/library/2027-01-01/dambo_1.png", new Uint8Array([4,5]).buffer);
let fails = 0;
const ok = (c, m) => { if (!c) { fails++; console.log("FAIL", m); } };
const O = "https://exodusy5351-lgtm.github.io";
const call = (path, { code, method = "GET", body, origin = O } = {}) => worker.fetch(new Request("https://w" + path, {
  method, headers: { ...(code ? { "X-Card-Code": code } : {}), ...(origin ? { Origin: origin } : {}), "Content-Type": "text/plain" }, body }), env);

ok((await call("/api/index", { code: "rc-654321" })).status === 200, "rc index");
ok((await (await call("/api/owner/index", { code: "owner-123456" })).json()).days[0] === 2, "owner index");
ok((await call("/api/owner/index", { code: "rc-654321" })).status === 403, "rc blocked from owner");
ok((await call("/api/owner/img/2026-12-19/00_cover.png", { code: "owner-123456" })).status === 200, "owner img");
ok((await call("/api/owner/img/2026-12-19/../x.png", { code: "owner-123456" })).status !== 200, "bad path");
ok((await call("/api/stats", { code: "rc-654321" })).status === 403, "rc no stats");
ok((await (await call("/api/owner/library/index", { code: "owner-123456" })).json()).days[0] === 3, "owner library index");
ok((await call("/api/owner/library/img/2027-01-01/dambo_1.png", { code: "owner-123456" })).status === 200, "owner library img");
ok((await call("/api/owner/library/index", { code: "rc-654321" })).status === 403, "rc blocked from library");
ok((await call("/api/owner/library/img/2027-01-01/../x.png", { code: "owner-123456" })).status !== 200, "library bad path");

// 영업방향 칼럼(승현님 코드로만)
ok((await (await call("/api/owner/columns", { code: "owner-123456" })).json()).columns.length === 0, "columns empty");
ok((await (await call("/api/owner/archive", { code: "owner-123456" })).json()).days.length === 0, "archive empty");
ok((await call("/api/owner/archive", { code: "rc-654321" })).status === 403, "rc blocked from archive");
ok((await call("/api/owner/columns", { code: "rc-654321" })).status === 403, "rc blocked from columns");
const col = (id, title) => ({ id, title, lead: "", sections: [{ heading: "h", body: "b", from_dates: [] }], refs: [], dates: ["2026-12-17"] });
let imp = await call("/api/owner/columns/import", { code: "owner-123456", method: "POST", body: JSON.stringify({ columns: [col("ganpye", "간폐신"), col("5dae", "5대")] }) });
ok(imp.status === 200 && (await imp.json()).count === 2, "columns import");
imp = await call("/api/owner/columns/import", { code: "owner-123456", method: "POST", body: JSON.stringify({ columns: [col("ganpye", "간폐신 새")] }) });
ok((await imp.json()).count === 2, "columns import merge");
const cj = await (await call("/api/owner/columns", { code: "owner-123456" })).json();
ok(cj.columns.find(c => c.id === "ganpye").title === "간폐신 새" && cj.columns.length === 2, "columns merged");
ok((await call("/api/owner/columns/import", { code: "owner-123456", method: "POST", body: JSON.stringify({ columns: [{ id: "../x", title: "t", sections: [] }] }) })).status === 400, "bad column id");
ok((await call("/api/owner/columns/import", { code: "rc-654321", method: "POST", body: JSON.stringify({ columns: [col("a", "b")] }) })).status === 403, "rc cannot import");

// hits
ok((await call("/api/hit", { method: "POST", body: '{"k":"open"}' })).status === 204, "open hit");
ok((await call("/api/hit", { method: "POST", body: '{"k":"open"}', origin: "https://evil.example" })).status === 403, "foreign origin");
for (let i = 0; i < 3; i++) await call("/api/hit", { method: "POST", body: JSON.stringify({ k: "click", link: "https://news.example/a", title: "간병비 기사", cat: "caregiving" }) });
await call("/api/hit", { method: "POST", body: JSON.stringify({ k: "click", link: "https://news.example/b", title: "투석", cat: "hospital_cost" }) });
ok((await call("/api/hit", { method: "POST", body: JSON.stringify({ k: "click", link: "javascript:alert(1)" }) })).status === 400, "bad link");
const st = await (await call("/api/stats", { code: "owner-123456" })).json();
ok(st.articles[0].link === "https://news.example/a" && st.articles[0].views === 3 && st.opens[0].n === 1, "stats " + JSON.stringify(st));

// push: 가짜 폰 키로 구독 → 알림 암호문을 파이썬(http_ece)으로 풀어 확인
const ua = await crypto.subtle.generateKey({ name: "ECDH", namedCurve: "P-256" }, true, ["deriveBits"]);
const uaPub = push.b64u(await crypto.subtle.exportKey("raw", ua.publicKey));
const auth = push.b64u(crypto.getRandomValues(new Uint8Array(16)));
const sub = { endpoint: "https://fcm.googleapis.com/fcm/send/abc123", keys: { p256dh: uaPub, auth } };
ok((await call("/api/push/sub", { method: "POST", body: JSON.stringify({ endpoint: "https://evil.example/x", keys: sub.keys }) })).status === 400, "bad endpoint");
ok((await call("/api/push/sub", { method: "POST", body: JSON.stringify(sub) })).status === 200, "sub ok");
await call("/api/push/sub", { method: "POST", body: JSON.stringify(sub) });   // 같은 폰 두 번 → 하나
const gone = { endpoint: "https://fcm.googleapis.com/fcm/send/gone1", keys: sub.keys };
await call("/api/push/sub", { method: "POST", body: JSON.stringify(gone) });
const key = await (await call("/api/push/key")).json();
ok(key.publicKey && key.publicKey.length > 80, "public key");
const captured = [];
globalThis.fetch = async (u, init) => { captured.push({ u, init }); return new Response(null, { status: u.includes("gone1") ? 410 : 201 }); };
const sr = await (await call("/api/push/send", { code: "owner-123456", method: "POST", body: JSON.stringify({ title: "아침열기", body: "오늘 기사 12건", url: O + "/morning_briefing/" }) })).json();
ok(sr.sent === 1 && sr.gone === 1 && sr.total === 2 && sr.next === null, "send " + JSON.stringify(sr));
const st2 = await (await call("/api/stats", { code: "owner-123456" })).json();
ok(st2.subscribers === 1, "gone removed");
ok((await call("/api/push/send", { code: "rc-654321", method: "POST", body: "{}" })).status === 403, "rc cannot push");
const d1 = await (await call("/api/push/send", { code: "owner-123456", method: "POST", body: JSON.stringify({ title: "t", body: "b", day: "2026-12-21" }) })).json();
const d2 = await (await call("/api/push/send", { code: "owner-123456", method: "POST", body: JSON.stringify({ title: "t", body: "b", day: "2026-12-21" }) })).json();
ok(!d1.skipped && d1.sent === 1 && d2.skipped === true, "하루 한 번 " + JSON.stringify([d1, d2]));
const sent = captured.find(c => c.u.includes("abc123"));
// 자료실 약관 표(승현님 코드로만)
ok((await (await call("/api/owner/yakgwan", { code: "owner-123456" })).json()).riders.length === 0, "yakgwan empty");
ok((await call("/api/owner/yakgwan", { code: "rc-654321" })).status === 403, "rc blocked from yakgwan");
ok((await call("/api/owner/yakgwan/import", { code: "owner-123456", method: "POST", body: JSON.stringify({ product: "p", riders: [] , s8: [], s5: [] }) })).status === 400, "yakgwan empty import refused");
ok((await call("/api/owner/yakgwan/import", { code: "owner-123456", method: "POST", body: JSON.stringify({ product: "p", riders: [{ no: "../x", name: "a", tbl: [] }], s8: [], s5: [] }) })).status === 400, "yakgwan bad no refused");
const yk = { product: "THE FIT", riders: [{ no: "14-1-1", name: "간병 특약", p: [351, 354], tbl: [] }], s8: [{ k: "C080", n: "후발성 백내장 수술", j: 1, p: 1199 }], s5: [] };
const yr = await call("/api/owner/yakgwan/import", { code: "owner-123456", method: "POST", body: JSON.stringify(yk) });
ok(yr.status === 200 && (await yr.json()).riders === 1, "yakgwan import");
const yg = await (await call("/api/owner/yakgwan", { code: "owner-123456" })).json();
ok(yg.product === "THE FIT" && yg.riders[0].no === "14-1-1" && yg.s8.length === 1 && yg.updated, "yakgwan read back");
ok((await call("/api/owner/yakgwan/import", { code: "rc-654321", method: "POST", body: JSON.stringify(yk) })).status === 403, "rc cannot import yakgwan");

writeFileSync(process.argv[3], JSON.stringify({
  body: Buffer.from(sent.init.body).toString("base64"),
  headers: sent.init.headers, vapidPub: key.publicKey,
  uaPriv: Buffer.from(await crypto.subtle.exportKey("pkcs8", ua.privateKey)).toString("base64"), auth,
}));
console.log(fails ? `worker test: ${fails} fail` : "worker test ok");
process.exit(fails ? 1 : 0);
