// verify 스킬: 카드 보관함 Worker(worker/src/index.js)를 내 컴퓨터에서 그대로 띄운다.
// 사용: node worker_local.mjs <worker/src 절대경로> <kv 폴더> <포트> <사이트 주소(Origin)>
// KV는 폴더의 파일(fake_kv.py가 쓴 것), 알림 서버(Durable Object)는 node:sqlite 메모리 DB.
// 접속 코드는 시험용 고정값: 승현님 = verify-owner-1234, RC = verify-rc-5678 (실제 코드 아님)
import http from "node:http";
import { DatabaseSync } from "node:sqlite";
import { readFileSync, writeFileSync, mkdirSync, existsSync } from "node:fs";
import { dirname, join } from "node:path";

const [srcDir, kvDir, port, origin] = process.argv.slice(2);
const { default: worker, Hub } = await import(join(srcDir, "index.js"));
const db = new DatabaseSync(":memory:");
const sql = { exec(q, ...b) { const st = db.prepare(q); const sel = /^\s*select/i.test(q); const rows = sel ? st.all(...b) : (st.run(...b), []); return { toArray: () => rows }; } };
const hubObj = new Hub({ storage: { sql } });
const safe = (k) => { if (k.split("/").includes("..") || k.startsWith("/")) throw new Error("bad key"); return join(kvDir, ...k.split("/")); };
const env = {
  OWNER_CODE: "verify-owner-1234", RC_CODE: "verify-rc-5678", ALLOWED_ORIGINS: origin,
  CARDS: {
    async get(k, t) {
      const p = safe(k); if (!existsSync(p)) return null;
      const buf = readFileSync(p);
      if (t === "text") return buf.toString("utf8");
      if (t === "json") return JSON.parse(buf.toString("utf8"));
      return buf.buffer.slice(buf.byteOffset, buf.byteOffset + buf.byteLength);
    },
    async put(k, v) { const p = safe(k); mkdirSync(dirname(p), { recursive: true }); writeFileSync(p, typeof v === "string" ? v : Buffer.from(v)); },
    async delete(k) {},
    async list() { return { keys: [] }; },
  },
  HUB: { idFromName: () => "x", get: () => ({ fetch: (u, init) => hubObj.fetch(new Request(u, init)) }) },
};
http.createServer(async (req, res) => {
  const chunks = []; for await (const c of req) chunks.push(c);
  const body = chunks.length && req.method !== "GET" && req.method !== "HEAD" ? Buffer.concat(chunks) : undefined;
  const r = new Request("https://achim-cards.verify.workers.dev" + req.url, { method: req.method, headers: req.headers, body });
  try {
    const out = await worker.fetch(r, env, { waitUntil() {} });
    res.writeHead(out.status, Object.fromEntries(out.headers));
    res.end(Buffer.from(await out.arrayBuffer()));
  } catch (e) { res.writeHead(500); res.end("worker error: " + e.message); console.error(e); }
}).listen(+port, "127.0.0.1", () => console.log("WORKER_READY " + port));
