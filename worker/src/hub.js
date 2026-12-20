// 비공개 저장소(Durable Object, 무료 SQLite): 알림 구독·알림 키·익명 조회 수
//   - 누가 봤는지는 저장하지 않는다(사람·기기·IP 정보 없음). 날짜별 기사 링크 → 누른 횟수, 날짜별 앱 연 기기 수만.
//   - KV는 하루 쓰기 1,000번 한도라 조회 수처럼 자주 쓰는 값은 여기에 둔다.
import { makeVapidKeys } from "./push.js";

const MAX_SUBS = 5000;          // 알림 구독 최대 수(영업단 규모의 몇 배)
const MAX_LINKS_PER_DAY = 400;  // 하루에 세는 기사 링크 수 상한(엉뚱한 요청으로 표가 커지는 걸 막음)
const KEEP_DAYS = 120;          // 조회 기록 보관 기간

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json; charset=utf-8" } });
}

export class HubStore {
  constructor(sql) {
    this.sql = sql;
    sql.exec("CREATE TABLE IF NOT EXISTS subs (id TEXT PRIMARY KEY, endpoint TEXT NOT NULL, p256dh TEXT NOT NULL, auth TEXT NOT NULL, created TEXT NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS hits (day TEXT NOT NULL, link TEXT NOT NULL, title TEXT, cat TEXT, n INTEGER NOT NULL, PRIMARY KEY (day, link))");
    sql.exec("CREATE TABLE IF NOT EXISTS opens (day TEXT PRIMARY KEY, n INTEGER NOT NULL)");
    sql.exec("CREATE TABLE IF NOT EXISTS conf (k TEXT PRIMARY KEY, v TEXT NOT NULL)");
  }

  rows(q, ...b) { return this.sql.exec(q, ...b).toArray(); }

  async vapid() {
    const r = this.rows("SELECT v FROM conf WHERE k = 'vapid'");
    if (r.length) return JSON.parse(r[0].v);
    const keys = await makeVapidKeys();
    this.sql.exec("INSERT OR IGNORE INTO conf (k, v) VALUES ('vapid', ?)", JSON.stringify(keys));
    return JSON.parse(this.rows("SELECT v FROM conf WHERE k = 'vapid'")[0].v);
  }

  addSub(id, s, today) {
    const exists = this.rows("SELECT 1 AS x FROM subs WHERE id = ?", id).length > 0;
    if (!exists && this.rows("SELECT count(*) AS c FROM subs")[0].c >= MAX_SUBS) return false;
    this.sql.exec("INSERT OR REPLACE INTO subs (id, endpoint, p256dh, auth, created) VALUES (?, ?, ?, ?, ?)", id, s.endpoint, s.p256dh, s.auth, today);
    return true;
  }

  removeSubs(ids) {
    for (const id of ids || []) this.sql.exec("DELETE FROM subs WHERE id = ?", String(id));
  }

  subs(offset, limit) {
    return this.rows("SELECT id, endpoint, p256dh, auth FROM subs ORDER BY id LIMIT ? OFFSET ?", limit, offset);
  }

  subCount() { return this.rows("SELECT count(*) AS c FROM subs")[0].c; }

  hit(h, today) {
    if (h.k === "open") {
      this.sql.exec("INSERT INTO opens (day, n) VALUES (?, 1) ON CONFLICT(day) DO UPDATE SET n = n + 1", today);
      return;
    }
    const known = this.rows("SELECT 1 AS x FROM hits WHERE day = ? AND link = ?", today, h.link).length > 0;
    if (!known && this.rows("SELECT count(*) AS c FROM hits WHERE day = ?", today)[0].c >= MAX_LINKS_PER_DAY) return;
    this.sql.exec("INSERT INTO hits (day, link, title, cat, n) VALUES (?, ?, ?, ?, 1) ON CONFLICT(day, link) DO UPDATE SET n = n + 1, title = excluded.title",
      today, h.link, h.title, h.cat);
  }

  prune(today) {
    const d = new Date(today + "T00:00:00Z");
    d.setUTCDate(d.getUTCDate() - KEEP_DAYS);
    const cut = d.toISOString().slice(0, 10);
    this.sql.exec("DELETE FROM hits WHERE day < ?", cut);
    this.sql.exec("DELETE FROM opens WHERE day < ?", cut);
  }

  stats(from, to) {
    const articles = this.rows(
      "SELECT link, max(title) AS title, max(cat) AS cat, sum(n) AS views FROM hits WHERE day BETWEEN ? AND ? GROUP BY link ORDER BY views DESC LIMIT 100", from, to);
    const opens = this.rows("SELECT day, n FROM opens WHERE day BETWEEN ? AND ? ORDER BY day", from, to);
    return { from, to, articles, opens, subscribers: this.subCount() };
  }
}

// Durable Object 본체: Worker가 내부 주소로 부른다(밖에서 직접 못 부름)
export class Hub {
  constructor(ctx) {
    this.store = new HubStore(ctx.storage.sql);
  }

  async fetch(req) {
    const url = new URL(req.url);
    const today = url.searchParams.get("today") || new Date().toISOString().slice(0, 10);
    const body = req.method === "POST" ? await req.json().catch(() => ({})) : {};
    const s = this.store;
    switch (url.pathname) {
      case "/vapid": return json(await s.vapid());
      case "/sub": return json({ ok: s.addSub(body.id, body.sub, today) });
      case "/unsub": s.removeSubs([body.id]); return json({ ok: true });
      case "/gone": s.removeSubs(body.ids); return json({ ok: true });
      case "/subs": return json({ subs: s.subs(+url.searchParams.get("offset") || 0, Math.min(+url.searchParams.get("limit") || 40, 40)), total: s.subCount() });
      case "/hit": s.hit(body, today); if (Math.random() < 0.02) s.prune(today); return json({ ok: true });
      case "/mark": {   // 하루 한 번만: 같은 값이 이미 적혀 있으면 already
        const k = String(body.k || "").slice(0, 40), v = String(body.v || "").slice(0, 40);
        const r = s.rows("SELECT v FROM conf WHERE k = ?", k);
        if (r.length && r[0].v === v) return json({ already: true });
        s.sql.exec("INSERT OR REPLACE INTO conf (k, v) VALUES (?, ?)", k, v);
        return json({ already: false });
      }
      case "/stats": return json(s.stats(url.searchParams.get("from") || today, url.searchParams.get("to") || today));
      default: return json({ error: "path" }, 404);
    }
  }
}
