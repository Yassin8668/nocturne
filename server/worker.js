// NOCTURNE community lyrics database.
// Anyone can share synced lyrics they made; anyone can search and reuse them.
// No delete/update endpoint exists on purpose — submissions are append-only.
const CORS = {
  "Access-Control-Allow-Origin": "*",
  "Access-Control-Allow-Methods": "GET,POST,OPTIONS",
  "Access-Control-Allow-Headers": "Content-Type",
};
const json = (obj, status = 200) =>
  new Response(JSON.stringify(obj), { status, headers: { ...CORS, "Content-Type": "application/json" } });

function norm(s) {
  return (s || "").toLowerCase()
    .replace(/[ً-ٰٟ]/g, "")
    .replace(/ي/g, "ی").replace(/ك/g, "ک").replace(/ة/g, "ه")
    .replace(/[^\p{L}\p{N} ]/gu, " ")
    .replace(/\s+/g, " ").trim();
}
async function sha256(text) {
  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(text));
  return [...new Uint8Array(buf)].map(b => b.toString(16).padStart(2, "0")).join("");
}
function timedLines(lrc) {
  return (lrc.match(/^\[\d+:\d+(?:\.\d+)?\].+$/gm) || []).length;
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (req.method === "OPTIONS") return new Response(null, { headers: CORS });
    const path = url.pathname.replace(/\/$/, "") || "/";

    if (path === "/" ) return json({ service: "nocturne-lyrics", ok: true });

    // Search / browse
    if (path === "/api/lyrics" && req.method === "GET") {
      const q = norm(url.searchParams.get("q") || "");
      const like = `%${q}%`;
      const rows = q
        ? await env.DB.prepare(
            `SELECT id,title,artist,lines,downloads,created_at FROM lyrics
             WHERE title_norm LIKE ?1 OR artist_norm LIKE ?1
             ORDER BY downloads DESC, created_at DESC LIMIT 50`).bind(like).all()
        : await env.DB.prepare(
            `SELECT id,title,artist,lines,downloads,created_at FROM lyrics
             ORDER BY created_at DESC LIMIT 50`).all();
      return json({ results: rows.results });
    }

    // Get one (and count the use)
    const one = path.match(/^\/api\/lyrics\/(\d+)$/);
    if (one && req.method === "GET") {
      const row = await env.DB.prepare(
        "SELECT id,title,artist,lrc,lines,downloads,created_at FROM lyrics WHERE id=?")
        .bind(+one[1]).first();
      if (!row) return json({ error: "not found" }, 404);
      await env.DB.prepare("UPDATE lyrics SET downloads=downloads+1 WHERE id=?")
        .bind(+one[1]).run();
      return json(row);
    }

    // Share synced lyrics
    if (path === "/api/lyrics" && req.method === "POST") {
      let body;
      try { body = await req.json(); } catch { return json({ error: "bad json" }, 400); }
      const title = String(body.title || "").trim().slice(0, 200);
      const artist = String(body.artist || "").trim().slice(0, 200);
      const lrc = String(body.lrc || "");
      if (!title) return json({ error: "title required" }, 400);
      if (lrc.length > 65536) return json({ error: "lyrics too large" }, 413);
      const lines = timedLines(lrc);
      if (lines < 3) return json({ error: "need at least 3 timed lines" }, 400);
      if (/https?:\/\//i.test(lrc)) return json({ error: "links not allowed in lyrics" }, 400);

      // gentle rate limit: 20 shares/day per IP
      const ip = req.headers.get("CF-Connecting-IP") || "unknown";
      const ipHash = await sha256("nocturne|" + ip);
      const day = new Date().toISOString().slice(0, 10);
      const seen = await env.DB.prepare(
        "SELECT count FROM submissions WHERE ip_hash=? AND day=?").bind(ipHash, day).first();
      if (seen && seen.count >= 20) return json({ error: "daily share limit" }, 429);

      const hash = await sha256(norm(title) + "|" + norm(artist) + "|" + lrc.trim());
      const dupe = await env.DB.prepare("SELECT id FROM lyrics WHERE hash=?").bind(hash).first();
      if (dupe) return json({ id: dupe.id, duplicate: true });

      const ins = await env.DB.prepare(
        `INSERT INTO lyrics(title,artist,title_norm,artist_norm,lrc,lines,hash,created_at)
         VALUES(?,?,?,?,?,?,?,?)`)
        .bind(title, artist, norm(title), norm(artist), lrc, lines, hash,
              new Date().toISOString()).run();
      await env.DB.prepare(
        `INSERT INTO submissions(ip_hash,day,count) VALUES(?,?,1)
         ON CONFLICT(ip_hash,day) DO UPDATE SET count=count+1`).bind(ipHash, day).run();
      return json({ id: ins.meta.last_row_id, duplicate: false }, 201);
    }

    return json({ error: "not found" }, 404);
  },
};
