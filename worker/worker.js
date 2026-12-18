/**
 * Cloudflare Worker: stranica ga zove (POST), a on pokreće GitHub Actions workflow koji prikuplja kvote.
 * GitHub token stoji ovde kao tajna - nikad na stranici.
 *
 * Promenljive (Settings -> Variables and Secrets):
 *   GITHUB_TOKEN    (Secret)  fine-grained token: samo ovaj repo, dozvola "Actions: Read and write"
 *   REPO            (Text)    npr. "EmulatE42/kladza"
 *   WORKFLOW        (Text)    "osvezi.yml"
 *   BRANCH          (Text)    "main"
 *   ALLOWED_ORIGIN  (Text)    npr. "https://emulate42.github.io"  (ili * za test)
 *   COOLDOWN_SEC    (Text)    npr. "180" - ne pokreći ponovo ako je poslednje pokretanje mlađe od ovoga
 */
export default {
  async fetch(request, env) {
    const cors = {
      "Access-Control-Allow-Origin": env.ALLOWED_ORIGIN || "*",
      "Access-Control-Allow-Methods": "POST, OPTIONS",
      "Access-Control-Allow-Headers": "Content-Type",
      "Content-Type": "application/json; charset=utf-8",
    };
    const odgovor = (telo, status = 200) => new Response(JSON.stringify(telo), { status, headers: cors });

    if (request.method === "OPTIONS") return new Response(null, { status: 204, headers: cors });
    if (request.method !== "POST") return odgovor({ poruka: "Koristi POST." }, 405);

    const origin = request.headers.get("Origin");
    if (env.ALLOWED_ORIGIN && env.ALLOWED_ORIGIN !== "*" && origin && origin !== env.ALLOWED_ORIGIN) {
      return odgovor({ poruka: "Nije dozvoljeno sa ove adrese." }, 403);
    }

    const api = `https://api.github.com/repos/${env.REPO}/actions/workflows/${env.WORKFLOW || "osvezi.yml"}`;
    const gh = {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`,
      Accept: "application/vnd.github+json",
      "X-GitHub-Api-Version": "2022-11-28",
      "User-Agent": "kladza-worker",
    };

    // 1) da li već radi ili je upravo završeno?
    const r = await fetch(`${api}/runs?per_page=1`, { headers: gh });
    if (!r.ok) return odgovor({ poruka: `GitHub API: ${r.status}` }, 502);
    const poslednji = (await r.json()).workflow_runs?.[0];
    if (poslednji) {
      if (["queued", "in_progress", "waiting", "requested", "pending"].includes(poslednji.status)) {
        return odgovor({ u_toku: true, poruka: "Prikupljanje je već u toku…" }, 202);
      }
      const proslo = (Date.now() - Date.parse(poslednji.created_at)) / 1000;
      const cooldown = Number(env.COOLDOWN_SEC || 180);
      if (proslo < cooldown) {
        return odgovor({ nedavno: true, poruka: `Kvote su osvežavane pre ${Math.round(proslo / 60)} min - sačekaj malo.` }, 200);
      }
    }

    // 2) pokreni workflow
    const d = await fetch(`${api}/dispatches`, {
      method: "POST",
      headers: { ...gh, "Content-Type": "application/json" },
      body: JSON.stringify({ ref: env.BRANCH || "main" }),
    });
    if (d.status !== 204) return odgovor({ poruka: `Pokretanje nije uspelo (GitHub ${d.status}).` }, 502);
    return odgovor({ pokrenuto: true, poruka: "Pokrenuto - prikupljam kvote…" }, 202);
  },
};
