/* Evroliga - igrači više/manje. Čita data.json koji pravi glavni.py. */
(function () {
  "use strict";
  const CFG = Object.assign({ WORKER_URL: "", AUTO_OSVEZI_MINUTA: 15, PROVERA_SEKUNDI: 15, MAX_CEKANJE_MINUTA: 8 },
    window.KLADZA_CONFIG || {});
  const $ = (s) => document.querySelector(s);
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  let D = null;            // podaci
  let tab = "predlozi";
  let otvoren = null;      // ključ otvorenog reda
  let sortSve = { kol: "ev", smer: -1 };
  let sortPred = { kol: "p", smer: -1 };      // Predlozi: podrazumevano po verovatnoći, opadajuće
  try { sortPred = JSON.parse(localStorage.getItem("kladza_sort_predlozi")) || sortPred; } catch (e) { /* */ }

  // tiket se čuva u browseru (localStorage) - ostaje i posle osvežavanja stranice
  const LS = { tiket: "kladza_tiket", knjiga: "kladza_tiket_knjiga", uplata: "kladza_tiket_uplata" };
  let tiket = [];
  try { tiket = JSON.parse(localStorage.getItem(LS.tiket) || "[]"); } catch (e) { tiket = []; }
  const sacuvajTiket = () => localStorage.setItem(LS.tiket, JSON.stringify(tiket));

  // ---------------- pomoćne ----------------
  const TZ = "Europe/Belgrade";
  function vreme(iso, saDanom = true) {
    const d = new Date(iso);
    const opt = saDanom ? { weekday: "short", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", timeZone: TZ }
      : { hour: "2-digit", minute: "2-digit", timeZone: TZ };
    return d.toLocaleString("sr-Latn-RS", opt);
  }
  function pre(iso) {
    const min = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
    if (min < 1) return "upravo";
    if (min < 60) return `pre ${min} min`;
    const h = Math.floor(min / 60);
    if (h < 48) return `pre ${h} h ${min % 60} min`;
    return `pre ${Math.floor(h / 24)} dana`;
  }
  const pct = (x) => (x == null ? "–" : (x * 100).toFixed(0) + "%");
  const evTxt = (x) => (x == null ? "–" : `<span class="${x > 0 ? "ev-plus" : "ev-minus"}">${x > 0 ? "+" : ""}${(x * 100).toFixed(1)}%</span>`);
  const klub = (c) => (D.klubovi[c] && D.klubovi[c][0]) || c;
  const knjiga = (k) => (D.kladionice[k] && D.kladionice[k].naziv) || k;
  const statNaziv = (s) => D.statistike[s] || s;
  const ime = (s) => {           // "OKOBO, ELIE" -> "Elie Okobo"
    const [p, i] = String(s).split(",").map((x) => x.trim().toLowerCase().replace(/(^|[\s\-'])\S/g, (m) => m.toUpperCase())
      .replace(/\b(Ii|Iii|Iv)\b/g, (m) => m.toUpperCase()));
    return i ? `${i} ${p}` : p;
  };
  const kljuc = (r) => `${r.game}|${r.pid}|${r.stat}|${r.linija}`;
  const lin = (x) => (Number.isInteger(x) ? x.toFixed(0) : x.toFixed(1));

  // ---------------- učitavanje ----------------
  async function ucitaj() {
    const r = await fetch(`data.json?t=${Date.now()}`, { cache: "no-store" });
    if (!r.ok) throw new Error("data.json nije dostupan");
    return r.json();
  }

  function zaglavlje() {
    $("#vreme").innerHTML = `Kvote prikupljene: <b>${esc(vreme(D.kvote_prikupljene))}</b> (${pre(D.kvote_prikupljene)})` +
      ` · ${D.odigrano_utakmica} odigranih utakmica u sezoni`;
    $("#knjige").innerHTML = Object.entries(D.kladionice).map(([k, v]) => {
      const kl = !v.ok ? "greska" : v.broj ? "" : "prazna";
      const txt = !v.ok ? "greška" : v.broj ? `${v.broj} kvota` : "nema ponude";
      return `<span class="knjiga ${kl}" title="${esc(v.poruka || "")}"><b>${esc(v.naziv)}</b> ${txt}</span>`;
    }).join("");
    const nu = D.neupareni || {};
    const sve = [...Object.entries(nu.igraci || {}), ...Object.entries(nu.utakmice || {})];
    $("#neupareni").hidden = !sve.length;
    $("#neupareni").innerHTML = sve.length
      ? `<summary>Neupareno sa EuroLeague podacima: ${sve.length}</summary><p>${sve.map(([k, n]) => `${esc(k)} (${n})`).join("<br>")}</p>` : "";
  }

  function popuniFiltere() {
    const fu = $("#f-utakmica"), fs = $("#f-stat");
    const pu = fu.value, ps = fs.value;
    fu.innerHTML = `<option value="">Sve utakmice</option>` + D.utakmice.map((g) =>
      `<option value="${g.game}">${esc(klub(g.home))} – ${esc(klub(g.away))} · ${esc(vreme(g.utc))}</option>`).join("");
    const st = [...new Set(D.redovi.map((r) => r.stat))];
    fs.innerHTML = `<option value="">Sve statistike</option>` + st.map((s) => `<option value="${s}">${esc(statNaziv(s))}</option>`).join("");
    fu.value = pu; fs.value = ps;
  }

  function filtriraj(redovi) {
    const g = $("#f-utakmica").value, s = $("#f-stat").value, q = $("#f-trazi").value.trim().toLowerCase();
    return redovi.filter((r) => (!g || String(r.game) === g) && (!s || r.stat === s) &&
      (!q || ime(r.igrac).toLowerCase().includes(q) || r.igrac.toLowerCase().includes(q)));
  }

  // ---------------- detalji reda ----------------
  function detalj(r) {
    const knj = Object.entries(r.knjige);
    const najV = r.najbolja_vise && r.najbolja_vise.kvota, najM = r.najbolja_manje && r.najbolja_manje.kvota;
    const tab = `<table><tr><th>Kladionica</th><th class="br">Više</th><th class="br">Manje</th></tr>` +
      knj.map(([k, b]) => `<tr><td>${esc(knjiga(k))}</td>
        <td class="br ${b.vise && b.vise === najV ? "najbolja" : ""}">${b.vise ?? "–"}</td>
        <td class="br ${b.manje && b.manje === najM ? "najbolja" : ""}">${b.manje ?? "–"}</td></tr>`).join("") + `</table>`;
    const vals = r.poslednje.map((x) => x.v);
    const max = Math.max(r.linija * 1.4, ...vals, 1);
    const stub = r.poslednje.map((x) => `<div class="stub" title="${x.kolo}. kolo ${x.kuca ? "vs" : "@"} ${esc(klub(x.opp))}, ${x.min} min">
        <div class="v">${x.v}</div><div class="s ${x.v > r.linija ? "preko" : ""}" style="height:${Math.max(2, (x.v / max) * 92)}px"></div>
        <div class="o">${esc(x.opp)}</div></div>`).join("");
    const crta = `<div class="linija-crta" style="bottom:${(r.linija / max) * 92 + 26}px" title="granica ${lin(r.linija)}"></div>`;
    const p = r.pogodci;
    const pov = r.povreda && (r.povreda.povredjen || (r.povreda.sansa != null && r.povreda.sansa < 1))
      ? `<div class="povreda">⚠ ${r.povreda.povredjen ? "povređen" : "upitan"} (šansa da igra ${pct(r.povreda.sansa)})</div>` : "";
    const k = kljuc(r);
    const dugmad = [["VIŠE", najV], ["MANJE", najM]].filter(([, kv]) => kv).map(([st, kv]) => {
      const na = naTiketu(k, st);
      return `<button class="tbtn2 ${na ? "na" : ""}" data-tiket="${esc(k)}|${st}">${na ? "✓" : "+"} ${st} ${kv} ${na ? "na tiketu" : "na tiket"}</button>`;
    }).join("");
    return `<div class="detalj">
      <div><h4>Kvote</h4>${tab}${pov}<div class="tiket-dugmad">${dugmad}</div></div>
      <div><h4>Poslednjih ${r.poslednje.length} utakmica (crta = granica ${lin(r.linija)})</h4>
        <div class="stubici">${crta}${stub || '<span class="mala">nema podataka</span>'}</div>
        <div class="brojke">
          <div><span>Model očekuje</span>${r.model.mu} (${r.model.minuti} min)</div>
          <div><span>Tržište očekuje</span>${r.trziste_mu ?? "–"}${r.neslaganje != null ? ` <span class="mala">(model ${r.neslaganje > 0 ? "+" : "−"}${Math.abs(Math.round(r.neslaganje * 100))}%)</span>` : ""}</div>
          <div><span>P(više) model / tržište / konačno</span>${pct(r.model.vise)}${r.model.vise_poravnato != null && Math.abs(r.model.vise_poravnato - r.model.vise) >= 0.005 ? ` <span class="mala">(poravnat sa tržištem ${pct(r.model.vise_poravnato)})</span>` : ""} / ${pct(r.trziste_vise)} / ${pct(r.konacno.vise)}</div>
          <div><span>Iznad granice</span>sezona ${p.sezona[0]}/${p.sezona[1]} · posl. 5: ${p.poslednjih5[0]}/${p.poslednjih5[1]} · protiv ${esc(r.opp)}: ${p.protiv[0]}/${p.protiv[1]}</div>
        </div>
        ${(r.odbijeno || []).includes("neslaganje") ? `<p class="mala">⚠ Nije predlog iako izgleda vredno: model i kladionice se previše razilaze, pa tržište verovatno zna nešto što model ne zna (uloga, povreda, novi igrač).</p>` : ""}
        ${razlaganje(r.model)}
      </div></div>`;
  }

  // šta je model uzeo u obzir (minuti i faktori)
  function razlaganje(m) {
    if (!m || !m.faktori) return "";
    const proc = (x) => { const d = Math.round((x - 1) * 100); return d === 0 ? "0%" : (d > 0 ? "+" : "−") + Math.abs(d) + "%"; };
    const min = (x) => (x == null || Math.abs(x) < 0.05 ? null : (x > 0 ? "+" : "−") + Math.abs(x).toFixed(1));
    const POZ = { G: "bek", F: "krilo", C: "centar" };
    const f = m.faktori;
    const delovi = [
      ["tempo", `tempo (${m.poseda ?? "–"} poseda)`], ["protivnik", `odbrana protivnika / DvP (${POZ[m.poz] || m.poz})`],
      ["dom", "domaći teren"], ["umor", `odmor i put (${m.umor || "–"})`], ["saigraci", "saigrači van sastava"],
      ["protivnik_bez", "protivniku fali igrač"],
    ].filter(([k]) => f[k] != null && Math.abs(f[k] - 1) >= 0.005)
      .map(([k, t]) => `<span class="faktor ${f[k] > 1 ? "plus" : "minus"}">${esc(t)} ${proc(f[k])}</span>`).join("");
    const mins = [["uloga", null], ["razlika_min", `razlika ${m.ocekivana_razlika > 0 ? "+" : ""}${m.ocekivana_razlika ?? ""}`],
      ["umor_min", "odmor/put"], ["saigraci_min", "saigrači"], ["novi_saigrac_min", "novi saigrač"]]
      .filter(([k, t]) => t && min(m[k])).map(([k, t]) => `${esc(t)} ${min(m[k])}`).join(" · ");
    const put = m.odmor_dana != null ? `${m.odmor_dana} dana odmora, ${m.put_km} km od prošle utakmice` : "";
    const ods = (m.odsutni_saigraci || []).length ? `<div><span>Fale saigrači</span>${m.odsutni_saigraci.map((x) => esc(ime(x))).join(", ")}</div>` : "";
    const odsO = (m.odsutni_protivnici || []).length ? `<div><span>Fale protivniku</span>${m.odsutni_protivnici.map((x) => esc(ime(x))).join(", ")}</div>` : "";
    return `<div class="brojke razlaganje">
      <div><span>Minuti</span>${m.minuti} · starter ${pct(m.uloga)}${mins ? " · " + mins : ""}</div>
      <div><span>Raspored</span>${esc(put) || "–"}</div>${ods}${odsO}
      <div><span>Korekcije učinka</span>${delovi || "bez većih korekcija"}</div></div>`;
  }

  function igracCelija(r) {
    const pov = r.povreda && r.povreda.povredjen ? ` <span class="povreda">⚠</span>` : "";
    return `<td class="igrac"><b>${esc(ime(r.igrac))}</b>${pov}<small>${esc(klub(r.tim))} ${r.kuca ? "vs" : "@"} ${esc(klub(r.opp))} · ${esc(vreme(r.utc))}</small></td>`;
  }

  // ---------------- tabovi ----------------
  const strana = (r) => (r.preporuka === "VIŠE" ? "vise" : "manje");
  const SORT_PRED = {
    igrac: (r) => ime(r.igrac), stat: (r) => statNaziv(r.stat), linija: (r) => r.linija, predlog: (r) => r.preporuka,
    kvota: (r) => (r.preporuka === "VIŠE" ? r.najbolja_vise : r.najbolja_manje).kvota,
    p: (r) => r.konacno[strana(r)], ev: (r) => r.ev, mu: (r) => r.model.mu,
    preko: (r) => {   // udeo utakmica u kojima bi predlog prošao
      const [n, u] = prosao(r, "sezona");
      return u ? n / u : 0;
    },
  };
  // [koliko puta bi predlog prošao, od koliko utakmica]: VIŠE = iznad linije, MANJE = ispod
  function prosao(r, kol) {
    if (r.preporuka === "MANJE") {
      if (r.ispod) return r.ispod[kol];
      const [n, u] = r.pogodci[kol];
      return [u - n, u];
    }
    return r.pogodci[kol];
  }

  function thSort(stanje, k, t, br, opis) {
    return `<th data-s="${k}" class="${br ? "br" : ""}" title="${esc(opis ? opis + " (klik = sortiraj)" : "Sortiraj")}">${t}${stanje.kol === k ? (stanje.smer > 0 ? " ▲" : " ▼") : ""}</th>`;
  }
  function sortiraj(redovi, mapa, stanje) {
    const f = mapa[stanje.kol] || mapa.ev;
    return redovi.sort((a, b) => { const x = f(a), y = f(b); return (x > y ? 1 : x < y ? -1 : 0) * stanje.smer; });
  }

  // pregled iznad tabele predloga: šta je ovde, koliko je granica nađeno i koliko ih je vredno
  function sazetakPredloga() {
    const sve = filtriraj(D.redovi);
    if (!sve.length) return "";
    const ps = D.podesavanja, N = sve.length;
    const minEv = ps.min_ev, minPct = Math.round(minEv * 100);
    const udeo = (n) => (N ? Math.round((n / N) * 100) : 0) + "%";
    const sEv = sve.filter((r) => r.ev != null);
    const neg = sEv.filter((r) => r.ev < 0).length;
    const mala = sEv.filter((r) => r.ev >= 0 && r.ev < minEv).length;
    const vredne = sEv.filter((r) => r.ev >= minEv);
    const pred = vredne.filter((r) => r.preporuka).length;
    const bez = N - sEv.length;
    const raz = { kvota: 0, povreda: 0, malo_utakmica: 0, nema_trzista: 0, neslaganje: 0, sporedna: 0 };
    vredne.filter((r) => !r.preporuka).forEach((r) => (r.odbijeno || []).forEach((x) => { if (x in raz) raz[x]++; }));
    const kladionice = Object.values(D.kladionice);
    const kvota = kladionice.reduce((a, k) => a + (k.broj || 0), 0);
    const sa = kladionice.filter((k) => k.broj).map((k) => `${esc(k.naziv)} ${k.broj}`).join(", ") || "nijedna";
    const filt = $("#f-utakmica").value || $("#f-stat").value || $("#f-trazi").value.trim();
    const izbaceno = [
      [raz.kvota, `zbog kvote preko ${ps.max_kvota} (previše rizično)`], [raz.povreda, "jer je igrač povređen ili upitan"],
      [raz.malo_utakmica, `jer igrač ima manje od ${ps.min_utakmica} odigrane utakmice`],
      [raz.nema_trzista, "jer nema procene kladionica (nijedna ne nudi obe strane za tog igrača)"],
      [raz.neslaganje, `jer se model i kladionice previše razilaze (više od ${Math.round((ps.max_neslaganje || 0.25) * 100)}% u očekivanju), pa tržište verovatno zna nešto što model ne zna`],
      [raz.sporedna, "jer su sporedne granice (stepenice tipa 15+, jednostrana kvota sa velikom maržom)"],
    ].filter(([n]) => n).map(([n, t]) => `<b>${n}</b> ${t}`).join(" · ");
    const kart = (t, n, opis) => `<div class="kartica"><span>${t}</span><b>${n}</b><span>${opis}</span></div>`;
    return `<div class="sazetak">
      <p>Ovde su granice na kojima, po našoj proceni, kladionica plaća više nego što bi trebalo. Šansa za svaku stranu je
        ${Math.round(ps.tezina_modela * 100)}% procena modela i ${Math.round((1 - ps.tezina_modela) * 100)}% ono što
        „misle" kladionice (iz njihovih kvota bez marže)${ps.centriranje ? `; model se pre toga ${ps.centriranje >= 1 ? "potpuno" : "delimično"} poravna sa
        tržištem po proseku (jer je inače sistematski niži), pa predlog zavisi od razlike među igračima, a ne od toga da li model generalno
        očekuje manje` : ""}. Predlog je granica čija je <b>očekivana dobit bar ${minPct}%</b>.
        Klik na red otvara detalje, a <b>+</b> dodaje par na tiket.</p>
      <p class="mala">Prikupljeno ${kvota} kvota (${sa}), to je ${N} granica (igrač + statistika + granica)${filt ? ", prikaz je za izabrane filtere" : ""}.
        Jedna granica može imati kvote više kladionica i za obe strane.</p>
      <div class="kartice">
        ${kart("Nisu vredne", neg, `${udeo(neg)} · očekivana dobit ispod 0`)}
        ${kart("Mala vrednost", mala, `${udeo(mala)} · dobit 0–${minPct}%`)}
        ${kart("Vredne", vredne.length, `${udeo(vredne.length)} · dobit ${minPct}%+`)}
        ${kart("Predlozi", pred, `${udeo(pred)} · vredne i prošle sve provere`)}
      </div>
      ${izbaceno ? `<p class="mala">Od ${vredne.length} vrednih nije predlog ${vredne.length - pred}: ${izbaceno}.
        ${vredne.length - pred < Object.values(raz).reduce((a, x) => a + x, 0) ? "Jedna granica može imati više razloga." : ""}</p>` : ""}
      ${bez ? `<p class="mala">${bez} granica nema dovoljno podataka o igraču za procenu.</p>` : ""}
    </div>`;
  }

  function tPredlozi() {
    return sazetakPredloga() + tabelaPredloga();
  }

  function tabelaPredloga() {
    const redovi = sortiraj(filtriraj(D.redovi.filter((r) => r.preporuka)), SORT_PRED, sortPred);
    if (!redovi.length) {
      const imaKvota = D.redovi.length > 0;
      return `<div class="prazno">${imaKvota ? "Trenutno nema granica gde model vidi vrednost (EV ≥ " + (D.podesavanja.min_ev * 100) + "%)."
        : "Kladionice još nisu objavile kvote za igrače za naredno kolo. Pogledaj tab <b>Projekcije</b> za fer granice."}</div>`;
    }
    const th = (k, t, br, opis) => thSort(sortPred, k, t, br, opis);
    const zag = `<tr>${th("igrac", "Igrač")}${th("stat", "Statistika")}${th("linija", "Granica", 1)}${th("predlog", "Predlog")}
      ${th("kvota", "Kvota", 1)}${th("p", "Verovatnoća", 1)}${th("ev", "Očekivana dobit", 1, "Prosečna zarada po uloženom dinaru (EV): verovatnoća × kvota − 1")}
      ${th("mu", "Očekuje: model / kladionice", 1, "Prosečan učinak igrača po modelu i po kvotama kladionica (nije granica)")}
      ${th("preko", "Prošao bi: sezona · posl. 5", 1, "U koliko utakmica ove sezone (i od poslednjih 5) bi ovaj predlog prošao: za VIŠE kad je igrač bio iznad granice, za MANJE kad je bio ispod")}<th class="br">Tiket</th></tr>`;
    const telo = redovi.map((r) => {
      const naj = r.preporuka === "VIŠE" ? r.najbolja_vise : r.najbolja_manje;
      const p = r.konacno[r.preporuka === "VIŠE" ? "vise" : "manje"];
      const k = kljuc(r);
      let h = `<tr class="red" data-k="${esc(k)}">${igracCelija(r)}<td>${esc(statNaziv(r.stat))}</td><td class="br"><b>${lin(r.linija)}</b></td>
        <td><span class="badge ${r.preporuka}">${r.preporuka}</span></td>
        <td class="br"><b>${naj.kvota}</b> <span class="mala">${esc(knjiga(naj.kladionica))}</span></td>
        <td class="br">${pct(p)}</td><td class="br">${evTxt(r.ev)}</td>
        <td class="br">${r.model.mu} / ${r.trziste_mu ?? "–"}</td>
        <td class="br">${prosao(r, "sezona").join("/")} · ${prosao(r, "poslednjih5").join("/")}</td>
        <td class="br"><button class="tbtn ${naTiketu(k, r.preporuka) ? "na" : ""}" data-tiket="${esc(k)}|${r.preporuka}"
          title="${naTiketu(k, r.preporuka) ? "Ukloni sa tiketa" : "Dodaj na tiket"}">${naTiketu(k, r.preporuka) ? "✓" : "+"}</button></td></tr>`;
      if (otvoren === k) h += `<tr class="detalji"><td colspan="10">${detalj(r)}</td></tr>`;
      return h;
    }).join("");
    return `<div class="tabela-wrap"><table><thead>${zag}</thead><tbody>${telo}</tbody></table></div>`;
  }

  const SORT_SVE = {
    igrac: (r) => ime(r.igrac), stat: (r) => statNaziv(r.stat), linija: (r) => r.linija, mu: (r) => r.model.mu,
    pm: (r) => r.model.vise, pt: (r) => r.trziste_vise ?? -1,
    nv: (r) => (r.najbolja_vise ? r.najbolja_vise.kvota : 0), nm: (r) => (r.najbolja_manje ? r.najbolja_manje.kvota : 0),
    ev: (r) => Math.max(r.ev_vise ?? -9, r.ev_manje ?? -9), knj: (r) => Object.keys(r.knjige).length,
  };
  // pojašnjenje iznad tabele "Sve granice"
  function uvodSve(redovi, samoGlavne) {
    const ps = D.podesavanja;
    const g = redovi.filter((r) => r.glavna).length;
    return `<div class="sazetak">
      <p>Ovde je <b>cela ponuda</b> kladionica za igrače, bez obzira da li model u njoj vidi vrednost. Svaki red je jedna granica
        (igrač + statistika + granica) sa najboljom kvotom za VIŠE i za MANJE među svim kladionicama. Klik na red otvara detalje,
        odakle par možeš dodati na tiket.</p>
      <p><b>Glavna granica</b> je ona na kojoj kladionica nudi <b>obe strane</b>, VIŠE i MANJE (npr. poeni 14.5: više 1.85 / manje 1.85).
        Kladionica je postavlja blizu onoga što očekuje, pa su obe strane približno jednako verovatne, i iz nje se računa šta
        kladionice „misle" (kolona P(više) tržište). Ostalo su <b>stepenice</b> (10+, 15+, 20+…): igraju se samo na VIŠE i obično
        imaju veću maržu. Filter <b>„samo glavne granice"</b> sakriva stepenice.</p>
      <dl class="kolone">
        <dt>Očekuje model</dt><dd>prosečan učinak igrača po modelu (nije granica)</dd>
        <dt>P(više) model / tržište</dt><dd>šansa da igrač pređe granicu po modelu i po kvotama kladionica bez marže; velika razlika = ne slažu se</dd>
        <dt>Najbolja više / manje</dt><dd>najveća kvota za tu stranu i kladionica koja je daje (– = ta strana se ne nudi)</dd>
        <dt>Očekivana dobit</dt><dd>za bolju od dve strane (piše koja); predlog postaje tek sa ${Math.round(ps.min_ev * 100)}%+, kvotom do ${ps.max_kvota} i ostalim proverama</dd>
        <dt>Kladionica</dt><dd>koliko kladionica nudi tu granicu</dd>
      </dl>
      <p class="mala">Prikazano ${redovi.length} granica${samoGlavne ? " (samo glavne)" : `: ${g} glavnih i ${redovi.length - g} stepenica`}.</p>
    </div>`;
  }

  function tSve() {
    let redovi = filtriraj(D.redovi);
    const samoGlavne = $("#f-glavne").checked;
    if (samoGlavne) redovi = redovi.filter((r) => r.glavna);
    if (!redovi.length) return uvodSve(redovi, samoGlavne) + `<div class="prazno">Nema granica za izabrane filtere.</div>`;
    sortiraj(redovi, SORT_SVE, sortSve);
    const th = (k, t, br, opis) => thSort(sortSve, k, t, br, opis);
    const zag = `<tr>${th("igrac", "Igrač")}${th("stat", "Statistika")}${th("linija", "Granica", 1)}${th("mu", "Očekuje model", 1, "Prosečan učinak igrača po modelu (nije granica)")}
      ${th("pm", "P(više) model", 1, "Šansa da igrač pređe granicu, po modelu")}${th("pt", "P(više) tržište", 1, "Šansa da igrač pređe granicu, po kvotama kladionica bez marže")}${th("nv", "Najbolja više", 1, "Najveća kvota za VIŠE i kladionica")}${th("nm", "Najbolja manje", 1, "Najveća kvota za MANJE i kladionica")}
      ${th("ev", "Očekivana dobit (bolja strana)", 1, "EV za bolju od dve strane: verovatnoća × kvota − 1")}${th("knj", "Kladionica", 1, "Koliko kladionica nudi ovu granicu")}</tr>`;
    const telo = redovi.slice(0, 600).map((r) => {
      const k = kljuc(r);
      const nv = r.najbolja_vise, nm = r.najbolja_manje;
      const bolja = (r.ev_vise ?? -9) >= (r.ev_manje ?? -9) ? ["više", r.ev_vise] : ["manje", r.ev_manje];
      const naT = tiket.find((x) => x.k === k);
      let h = `<tr class="red ${naT ? "na-tiketu" : ""}" data-k="${esc(k)}">${igracCelija(r)}<td>${esc(statNaziv(r.stat))}${naT ? ` <span class="badge ${naT.strana}" title="na tiketu">✓</span>` : ""}</td><td class="br"><b>${lin(r.linija)}</b></td>
        <td class="br">${r.model.mu}</td><td class="br">${pct(r.model.vise)}</td><td class="br">${pct(r.trziste_vise)}</td>
        <td class="br">${nv ? `${nv.kvota} <span class="mala">${esc(knjiga(nv.kladionica))}</span>` : "–"}</td>
        <td class="br">${nm ? `${nm.kvota} <span class="mala">${esc(knjiga(nm.kladionica))}</span>` : "–"}</td>
        <td class="br">${evTxt(bolja[1])} <span class="mala">${bolja[0]}</span></td><td class="br">${Object.keys(r.knjige).length}</td></tr>`;
      if (otvoren === k) h += `<tr class="detalji"><td colspan="10">${detalj(r)}</td></tr>`;
      return h;
    }).join("");
    const vise = redovi.length > 600 ? `<p class="mala">Prikazano prvih 600 od ${redovi.length} - suzi filtere.</p>` : "";
    return uvodSve(redovi, samoGlavne) + `<div class="tabela-wrap"><table id="t-sve"><thead>${zag}</thead><tbody>${telo}</tbody></table></div>${vise}`;
  }

  function uvodProjekcije(n) {
    return `<div class="sazetak">
      <p>Ovde je šta <b>model očekuje</b> za svakog bitnog igrača narednog kola, i kad kladionice još nemaju kvote za igrače
        (obično ih postave tek na dan utakmice). Ovo je čist model, bez kvota kladionica, pa su ovo procene, a ne predlozi:
        da li se isplati igrati vidiš u tabu Predlozi, kad stignu kvote.</p>
      <p>Za svaku statistiku stoje dva broja, npr. <b>15.1</b> <span class="mala">fer 14.5</span>:</p>
      <dl class="kolone">
        <dt>15.1 (prosek)</dt><dd>koliko model očekuje u proseku, uz minute, formu, prošlu sezonu, protivnika i ko fali</dd>
        <dt>fer 14.5</dt><dd>granica na kojoj model vidi 50/50. Ako kladionica ponudi nižu granicu, model naginje ka VIŠE, a ako ponudi višu, ka MANJE</dd>
        <dt>Minuti</dt><dd>koliko minuta model očekuje da će igrač igrati</dd>
        <dt>PIR</dt><dd>indeks korisnosti (isti kao u Dunkest fantasy-ju)</dd>
      </dl>
      <p class="mala">Fer granica je često malo ispod proseka: igrač obično postigne oko svog tipičnog broja, a povremeno ima mnogo
        veću večer koja diže prosek. Prikazano ${n} igrača: bar 3 odigrane utakmice i u proseku bar 12 minuta u poslednjih 5.
        Projekcije se osvežavaju kad se pokrene glavni.py.</p>
    </div>`;
  }

  function tProjekcije() {
    const g = $("#f-utakmica").value, q = $("#f-trazi").value.trim().toLowerCase();
    const P = D.projekcije.filter((r) => (!g || String(r.game) === g) && (!q || ime(r.igrac).toLowerCase().includes(q)));
    if (!P.length) return uvodProjekcije(0) + `<div class="prazno">Nema projekcija za naredno kolo.</div>`;
    const S = ["PTS", "REB", "AST", "3PM", "PRA", "PIR"];
    const po = new Map();      // Map čuva redosled (po vremenu utakmice)
    P.forEach((r) => { if (!po.has(r.game)) po.set(r.game, []); po.get(r.game).push(r); });
    const celija = (x) => x ? `<td class="br"><b>${x.mu}</b> <span class="mala">fer ${lin(x.fer)}</span></td>` : "<td></td>";
    const naslov = (s) => `<th class="br" title="${esc(statNaziv(s))}: prosek po modelu i fer granica (50/50)">${esc(statNaziv(s))}</th>`;
    return uvodProjekcije(P.length) +
      [...po.values()].map((rs) => {
        const u = rs[0];
        const dom = u.kuca ? u.tim : u.opp, gos = u.kuca ? u.opp : u.tim;
        const telo = rs.map((r) => `<tr>${`<td class="igrac"><b>${esc(ime(r.igrac))}</b>${r.povreda && r.povreda.povredjen ? ' <span class="povreda">⚠ povređen</span>' : ""}<small>${esc(klub(r.tim))}</small></td>`}
          <td class="br">${r.minuti}</td>${S.map((s) => celija(r.stat[s])).join("")}</tr>`).join("");
        return `<h3 class="utakmica-naslov">${esc(klub(dom))} – ${esc(klub(gos))} <small>${esc(vreme(u.utc))}</small></h3>
          <div class="tabela-wrap"><table><thead><tr><th>Igrač</th><th class="br" title="Očekivani minuti">Minuti</th>${S.map(naslov).join("")}</tr></thead>
          <tbody>${telo}</tbody></table></div>`;
      }).join("");
  }


  const znak = (x, d = 2) => (x == null ? "–" : (x > 0 ? "+" : "") + x.toFixed(d));
  const roiTxt = (x) => (x == null ? "–" : (x > 0 ? "+" : "") + (x * 100).toFixed(1) + "%");
  const danTxt = (d) => { const [, m, dd] = d.split("-"); return `${+dd}.${+m}.`; };

  // tabela grupa (po statistici / po strani)
  function tabelaGrupa(naslov, kolona, grupe, naziv) {
    const kljucevi = Object.keys(grupe || {});
    if (!kljucevi.length) return "";
    const telo = kljucevi.map((k) => { const g = grupe[k];
      return `<tr><td>${naziv(k)}</td><td class="br">${g.n}</td><td class="br">${g.w} – ${g.l}${g.p ? ` <span class="mala">(${g.p} povr.)</span>` : ""}</td>
        <td class="br ${g.profit >= 0 ? "W" : "L"}">${znak(g.profit)}</td><td class="br">${roiTxt(g.roi)}</td></tr>`; }).join("");
    return `<div><h3 class="podnaslov">${naslov}</h3><div class="tabela-wrap"><table><thead><tr><th>${kolona}</th>
      <th class="br">Završenih</th><th class="br">Pog. – prom.</th><th class="br">Profit</th><th class="br">ROI</th></tr></thead><tbody>${telo}</tbody></table></div></div>`;
  }

  // kalibracija: predlozi + sve glavne granice iz arhive
  function tabelaKalibracije(kp, ka) {
    const opseg = (k) => (k.od === 0 ? `ispod ${Math.round(k.do * 100)}%` : k.do >= 1 ? `${Math.round(k.od * 100)}% i više` : `${Math.round(k.od * 100)}–${Math.round(k.do * 100)}%`);
    const cel = (k) => (k && k.n ? `<td class="br">${k.n}</td><td class="br">${pct(k.procena)}</td><td class="br"><b>${pct(k.stvarno)}</b></td>`
      : `<td class="br mala">0</td><td class="br">–</td><td class="br">–</td>`);
    const redovi = kp.map((k, i) => `<tr><td>${opseg(k)}</td>${cel(k)}${cel(ka && ka[i])}</tr>`).join("");
    return `<div><h3 class="podnaslov">Kalibracija: da li procena odgovara stvarnosti</h3>
      <div class="tabela-wrap"><table><thead><tr><th>Procena modela</th><th class="br">Predloga</th><th class="br">Procena</th><th class="br">Prošlo</th>
      <th class="br">Glavnih granica</th><th class="br">Procena</th><th class="br">Prošlo</th></tr></thead><tbody>${redovi}</tbody></table></div>
      <p class="mala">Levo su predlozi (procena za odigranu stranu), desno sve glavne granice iz arhive (procena za verovatniju stranu).
      Ako model valja, „Prošlo" je blizu „Procene". Ako je stalno niže, model je previše samouveren. Povraćaji se ne računaju.</p></div>`;
  }

  // grafikon: zbirni profit po danima utakmica (jedna serija, nula kao osnova, pomeranje miša pokazuje dan)
  function grafikonProfita(dani) {
    if (!dani || !dani.length) return `<div class="prazno mala">Grafikon profita se pojavljuje posle prvih završenih predloga.</div>`;
    const W = 720, H = 220, L = 46, R = 64, T = 14, B = 28;
    const vr = dani.map((d) => d.ukupno);
    let lo = Math.min(0, ...vr), hi = Math.max(0, ...vr);
    if (hi - lo < 2) { hi += 1; lo -= 1; }
    const korak = [0.5, 1, 2, 5, 10, 20, 50, 100].find((k) => (hi - lo) / k <= 5) || 200;
    lo = Math.floor(lo / korak) * korak; hi = Math.ceil(hi / korak) * korak;
    const x = (i) => (dani.length === 1 ? L + (W - L - R) / 2 : L + (i * (W - L - R)) / (dani.length - 1));
    const y = (v) => T + ((hi - v) * (H - T - B)) / (hi - lo);
    let mreza = "";
    for (let v = lo; v <= hi + 1e-9; v += korak) {
      mreza += `<line x1="${L}" x2="${W - R}" y1="${y(v)}" y2="${y(v)}" class="${Math.abs(v) < 1e-9 ? "g-nula" : "g-mreza"}"/>
        <text x="${L - 6}" y="${y(v) + 4}" class="g-osa" text-anchor="end">${v > 0 ? "+" : ""}${+v.toFixed(1)}</text>`;
    }
    const iks = [0, Math.floor((dani.length - 1) / 2), dani.length - 1].filter((v, i, a) => a.indexOf(v) === i);
    const xOznake = iks.map((i) => `<text x="${x(i)}" y="${H - 8}" class="g-osa" text-anchor="${dani.length === 1 ? "middle" : i === 0 ? "start" : i === dani.length - 1 ? "end" : "middle"}">${danTxt(dani[i].dan)}</text>`).join("");
    const put = dani.map((d, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(d.ukupno).toFixed(1)}`).join(" ");
    const zad = dani[dani.length - 1];
    return `<div class="grafikon" data-dani='${esc(JSON.stringify(dani))}'>
      <svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Zbirni profit po danima: sada ${znak(zad.ukupno)} jedinica">
        ${mreza}${xOznake}
        <path d="${put}" class="g-linija"/>
        ${dani.length === 1 ? `<circle cx="${x(0)}" cy="${y(zad.ukupno)}" r="4" class="g-tacka"/>` : ""}
        <text x="${x(dani.length - 1) + 8}" y="${y(zad.ukupno) + 4}" class="g-vrednost">${znak(zad.ukupno)} j.</text>
        <line class="g-krst" y1="${T}" y2="${H - B}" x1="0" x2="0" visibility="hidden"/>
        <circle class="g-tacka g-hover" r="5" cx="0" cy="0" visibility="hidden"/>
        <rect x="${L}" y="${T}" width="${W - L - R}" height="${H - T - B}" fill="transparent" class="g-zona"
          data-l="${L}" data-r="${W - R}" data-lo="${lo}" data-hi="${hi}" data-t="${T}" data-b="${H - B}"/>
      </svg><div class="g-tooltip" hidden></div></div>
      <details class="mala"><summary>Tabela po danima</summary><div class="tabela-wrap uska"><table><thead><tr><th>Dan</th>
        <th class="br">Pog. – prom.</th><th class="br">Profit dana</th><th class="br">Ukupno</th></tr></thead><tbody>
        ${dani.map((d) => `<tr><td>${danTxt(d.dan)}</td><td class="br">${d.w} – ${d.l}</td><td class="br">${znak(d.profit)}</td><td class="br">${znak(d.ukupno)}</td></tr>`).join("")}
      </tbody></table></div></details>`;
  }

  function vezaGrafikona() {
    const g = $("#sadrzaj .grafikon");
    if (!g) return;
    const dani = JSON.parse(g.dataset.dani), svg = g.querySelector("svg"), zona = g.querySelector(".g-zona");
    const krst = g.querySelector(".g-krst"), tacka = g.querySelector(".g-hover"), tip = g.querySelector(".g-tooltip");
    const z = zona.dataset, Lx = +z.l, Rx = +z.r, lo = +z.lo, hi = +z.hi, T = +z.t, B = +z.b;
    const xi = (i) => (dani.length === 1 ? (Lx + Rx) / 2 : Lx + (i * (Rx - Lx)) / (dani.length - 1));
    const yv = (v) => T + ((hi - v) * (B - T)) / (hi - lo);
    const skriti = () => { krst.setAttribute("visibility", "hidden"); tacka.setAttribute("visibility", "hidden"); tip.hidden = true; };
    zona.addEventListener("pointermove", (e) => {
      const p = svg.createSVGPoint(); p.x = e.clientX; p.y = e.clientY;
      const sx = p.matrixTransform(svg.getScreenCTM().inverse()).x;
      let i = 0, naj = Infinity;
      dani.forEach((_, k) => { const d = Math.abs(xi(k) - sx); if (d < naj) { naj = d; i = k; } });
      const d = dani[i], cx = xi(i), cy = yv(d.ukupno);
      krst.setAttribute("x1", cx); krst.setAttribute("x2", cx); krst.setAttribute("visibility", "visible");
      tacka.setAttribute("cx", cx); tacka.setAttribute("cy", cy); tacka.setAttribute("visibility", "visible");
      tip.innerHTML = `<b>${danTxt(d.dan)}</b><br>${d.w} – ${d.l}${d.p ? ` (${d.p} povr.)` : ""} · dan ${znak(d.profit)}<br>ukupno <b>${znak(d.ukupno)} j.</b>`;
      tip.hidden = false;
      const r = g.getBoundingClientRect(), s = svg.getBoundingClientRect();
      const px = s.left - r.left + (cx / svg.viewBox.baseVal.width) * s.width;
      tip.style.left = Math.min(Math.max(px - tip.offsetWidth / 2, 0), r.width - tip.offsetWidth) + "px";
    });
    zona.addEventListener("pointerleave", skriti);
  }

  function tRezultati() {
    const s = D.pracenje, a = D.arhiva || {}, c = a.clv || {};
    const uvod = `<div class="sazetak">
      <p>Ovde se vidi kako su prošli <b>predlozi</b>. Pamti se predlog iz poslednjeg pokretanja pre početka utakmice, sa tada najboljom kvotom.
        Posle utakmice se iz zapisnika proverava da li je prošao. Ulog je uvek 1 jedinica (j.), pa je profit za pogodak kvota − 1, a za promašaj −1.
        Ako je igrač ostvario tačno granicu, ulog se vraća. Ako nije igrao, opklada se poništava.</p>
      <p>Pored predloga, program pamti i <b>sve glavne granice</b> (i one koje nisu predložene), sa ishodom. Na njima se proverava da li model
        dobro procenjuje, a <code>python test_modela.py --kvote</code> na njima podešava težinu modela i prag dobiti.
        Arhiva sada ima <b>${a.ukupno ?? 0}</b> granica, od toga <b>${a.sa_ishodom ?? 0}</b> glavnih sa ishodom.</p>
      <dl class="kolone">
        <dt>ROI</dt><dd>profit podeljen sa brojem uloga (bez povraćaja). Na malom uzorku je pretežno sreća: tek posle nekoliko stotina predloga nešto govori.</dd>
        <dt>Kretanje kvote</dt><dd>kvota kad se predlog prvi put pojavio naspram kvote na istoj granici pred početak utakmice. Ako je kvota pred početak
          bila niža (tržište otišlo na našu stranu), to je dobar znak, nezavisno od ishoda. To je najbrži pokazatelj da li model nalazi pravu vrednost.</dd>
      </dl></div>`;
    const clvTxt = c.n ? `<b class="${c.prosek >= 0 ? "W" : "L"}">${roiTxt(c.prosek)}</b><span class="mala">${c.n} predloga · bolja kod ${c.pozitivnih}, lošija kod ${c.negativnih}</span>`
      : `<b>–</b><span class="mala">još nema predloga sa kvotom pred početak</span>`;
    const pomer = (c.granica_povoljno || c.granica_nepovoljno)
      ? `<span class="mala">granica pomerena: ${c.granica_povoljno} u našu korist, ${c.granica_nepovoljno} protiv</span>` : "";
    const kart = `<div class="kartice">
      <div class="kartica"><span>Završenih predloga</span><b>${s.ukupno}</b></div>
      <div class="kartica"><span>Pogođeno – promašeno</span><b>${s.pogodaka} – ${s.promasaja}</b></div>
      <div class="kartica"><span>Profit (ulog 1 j.)</span><b class="${s.profit >= 0 ? "W" : "L"}">${znak(s.profit)}</b></div>
      <div class="kartica"><span>ROI</span><b>${roiTxt(s.roi)}</b></div>
      <div class="kartica"><span>Na čekanju</span><b>${s.na_cekanju}</b></div>
      <div class="kartica"><span>Kretanje kvote (prva → pred početak)</span>${clvTxt}${pomer}</div></div>`;
    const grafikon = `<h3 class="podnaslov">Profit kroz vreme (zbirno, po danima utakmica)</h3>${grafikonProfita(s.po_danu)}`;
    const podela = `<div class="dve-kolone">
      ${tabelaGrupa("Po statistici", "Statistika", s.po_statistici, statNaziv) || ""}
      ${tabelaGrupa("Po strani", "Strana", s.po_strani, (k) => `<span class="badge ${k}">${k}</span>`) || ""}</div>`;
    const kal = s.kalibracija ? tabelaKalibracije(s.kalibracija, a.kalibracija) : "";
    if (!s.poslednji.length) return uvod + kart + grafikon + kal + `<div class="prazno">Još nema praćenih predloga.</div>`;
    const kv = (x) => (x.kvota_prva && Math.abs(x.kvota_prva - x.kvota) > 1e-9
      ? `<span class="mala">${x.kvota_prva} →</span> ${x.kvota}` : `${x.kvota}`);
    const telo = s.poslednji.map((x) => `<tr><td>${esc(vreme(x.utc))}</td><td class="igrac"><b>${esc(ime(x.igrac))}</b><small>${esc(klub(x.tim))} – ${esc(klub(x.opp))}</small></td>
      <td>${esc(x.stat)} ${lin(x.linija)}</td><td><span class="badge ${x.strana}">${x.strana}</span></td>
      <td class="br">${kv(x)} <span class="mala">${esc(knjiga(x.kladionica))}</span></td><td class="br">${pct(x.verovatnoca)}</td><td class="br">${evTxt(x.ev)}</td>
      <td class="br">${x.ostvareno ?? "–"}</td><td class="${x.rezultat || ""}">${{ W: "✓ prošao", L: "✗ pao", P: "povraćaj", X: "nije igrao" }[x.rezultat] || "čeka"}</td></tr>`).join("");
    return uvod + kart + grafikon + podela + kal + `<h3 class="podnaslov">Svi praćeni predlozi</h3><div class="tabela-wrap"><table><thead><tr><th>Utakmica</th><th>Igrač</th><th>Granica</th><th>Strana</th>
      <th class="br" title="prva kvota → poslednja pred početak">Kvota</th><th class="br">Procena</th>
      <th class="br">Očekivana dobit</th><th class="br">Ostvareno</th><th>Ishod</th></tr></thead><tbody>${telo}</tbody></table></div>`;
  }

  // ---------------- tiket ----------------
  const strKey = (st) => (st === "VIŠE" ? "vise" : "manje");
  const naTiketu = (k, st) => tiket.some((x) => x.k === k && x.strana === st);
  const redZa = (k) => D && D.redovi.find((r) => kljuc(r) === k);

  function prebaciTiket(k, st) {
    const i = tiket.findIndex((x) => x.k === k);
    if (i >= 0 && tiket[i].strana === st) { tiket.splice(i, 1); }
    else {
      const r = redZa(k);
      if (!r) return;
      const naj = r[st === "VIŠE" ? "najbolja_vise" : "najbolja_manje"];
      const par = { k, strana: st, pid: r.pid, igrac: r.igrac, tim: r.tim, opp: r.opp, kuca: r.kuca, utc: r.utc, game: r.game,
        stat: r.stat, linija: r.linija, kvota0: naj && naj.kvota, kladionica0: naj && naj.kladionica };
      if (i >= 0) tiket[i] = par; else tiket.push(par);   // obe strane iste linije ne mogu zajedno
    }
    sacuvajTiket();
    prikazi();
  }

  // trenutno stanje para: kvote po kladionicama, verovatnoća, upozorenja
  function stanjePara(x) {
    const r = redZa(x.k);
    if (!r) return { nema: true };
    const sk = strKey(x.strana);
    const kvote = {};
    Object.entries(r.knjige).forEach(([kn, b]) => { if (b[sk]) kvote[kn] = b[sk]; });
    const naj = r[sk === "vise" ? "najbolja_vise" : "najbolja_manje"];
    return { r, kvote, naj, p: r.konacno[sk], ev: r[sk === "vise" ? "ev_vise" : "ev_manje"] };
  }

  function obracun(parovi, knj) {
    // knj = "" -> najbolja kvota za svaki par (može biti kod različitih kladionica)
    let kvota = 1, p = 1, fale = 0;
    parovi.forEach(({ st }) => {
      if (st.nema) { fale++; return; }
      const kv = knj ? st.kvote[knj] : st.naj && st.naj.kvota;
      if (!kv) { fale++; return; }
      kvota *= kv; p *= st.p;
    });
    return { kvota, p, ev: p * kvota - 1, fale };
  }

  // kladionica koja ima SVE parove, sa najvećom ukupnom kvotom ("" ako nijedna nema sve)
  function najboljaKnjiga(parovi) {
    const pune = Object.keys(D.kladionice).map((kn) => [kn, obracun(parovi, kn)])
      .filter(([, o]) => !o.fale).sort((a, b) => b[1].kvota - a[1].kvota);
    return pune.length ? pune[0][0] : "";
  }

  // najbolja kvota za svaki par -> parovi grupisani po kladionici (svaka grupa je poseban tiket)
  function podela(parovi) {
    const g = new Map();
    parovi.forEach((p) => {
      const kn = p.st.naj && p.st.naj.kladionica;
      if (!kn) return;
      if (!g.has(kn)) g.set(kn, []);
      g.get(kn).push(p);
    });
    return g;
  }

  function tTiket() {
    if (!tiket.length) {
      return `<div class="prazno">Tiket je prazan. Dodaj predloge dugmetom <b>+</b> u tabu Predlozi,
        ili otvori bilo koji red (klik na red) i izaberi VIŠE/MANJE.</div>`;
    }
    const parovi = tiket.map((x) => ({ x, st: stanjePara(x) }));
    const knjige = Object.keys(D.kladionice).filter((kn) => parovi.some(({ st }) => st.kvote && st.kvote[kn]));
    // podrazumevano: kladionica sa svim parovima i najvećom ukupnom kvotom
    let izbor = localStorage.getItem(LS.knjiga);
    if (izbor == null || (izbor && !knjige.includes(izbor))) izbor = najboljaKnjiga(parovi);
    const uplata = Number(localStorage.getItem(LS.uplata) || 100);
    const o = obracun(parovi, izbor);
    // "najbolja kvota za svaki par": ako su parovi kod više kladionica, to su ODVOJENI tiketi
    const grupe = izbor ? new Map() : podela(parovi);
    const podeljen = grupe.size > 1;

    // upozorenja
    const upoz = [];
    const brojPo = (f) => parovi.reduce((m, { x }) => m.set(f(x), (m.get(f(x)) || 0) + 1), new Map());
    if ([...brojPo((x) => x.pid || x.igrac).values()].some((n) => n > 1))
      upoz.push("Isti igrač je više puta na tiketu: ishodi su jako povezani (ako malo igra, padaju svi).");
    if ([...brojPo((x) => x.game).values()].some((n) => n > 1))
      upoz.push("Više parova iz iste utakmice: ishodi su povezani, a kladionice često ne dozvoljavaju takvo kombinovanje.");
    if (tiket.length > 4) upoz.push(`${tiket.length} parova: verovatnoća prolaza naglo pada sa svakim novim parom.`);
    const starost = (Date.now() - new Date(D.kvote_prikupljene).getTime()) / 60000;
    if (starost > 60) upoz.push(`Kvote su prikupljene ${pre(D.kvote_prikupljene)} - osveži pre uplate.`);
    if (o.fale && izbor) upoz.push(`${o.fale} par(a) nema kod izabrane kladionice - nisu uračunati u ukupnu kvotu.`);
    if (podeljen) {
      const sve = najboljaKnjiga(parovi);
      upoz.push(`Najbolje kvote su kod ${grupe.size} različite kladionice, pa ovo nije jedan tiket nego ${grupe.size} odvojena ` +
        `(podela je ispod). Svaki prolazi ili pada nezavisno.` +
        (sve ? ` Ako hoćeš jedan tiket, izaberi kladionicu gore (sve parove ima ${knjiga(sve)}).` : " Nijedna kladionica nema sve parove."));
    }

    const redovi = parovi.map(({ x, st }, i) => {
      const poceo = new Date(x.utc).getTime() < Date.now();
      const kv = st.nema ? null : (izbor ? st.kvote[izbor] : st.naj && st.naj.kvota);
      const napomene = [];
      if (st.nema) napomene.push(poceo ? "utakmica je počela" : "više nije u ponudi");
      else {
        if (poceo) napomene.push("utakmica je počela");
        if (st.ev != null && st.ev < 0) napomene.push("par sam nema vrednost (EV < 0)");
        if (!kv) napomene.push("nema kod ove kladionice");
        if (st.r.povreda && st.r.povreda.povredjen) napomene.push("⚠ povređen");
        if (x.kvota0 && st.naj && Math.abs(st.naj.kvota - x.kvota0) >= 0.01)
          napomene.push(`kvota ${x.kvota0} → ${st.naj.kvota}`);
      }
      return `<tr><td class="igrac"><b>${esc(ime(x.igrac))}</b><small>${esc(klub(x.tim))} ${x.kuca ? "vs" : "@"} ${esc(klub(x.opp))} · ${esc(vreme(x.utc))}</small></td>
        <td>${esc(statNaziv(x.stat))} <b>${lin(x.linija)}</b></td><td><span class="badge ${x.strana}">${x.strana}</span></td>
        <td class="br ${kv ? "" : "L"}"><b>${kv ?? "–"}</b>${!izbor && st.naj ? ` <span class="mala">${esc(knjiga(st.naj.kladionica))}</span>` : ""}</td>
        <td class="br">${st.nema ? "–" : pct(st.p)}</td><td class="br">${st.nema ? "–" : evTxt(st.ev)}</td>
        <td class="mala napomena">${napomene.map(esc).join(" · ")}</td>
        <td class="br"><button class="ukloni" data-ukloni="${i}" title="Ukloni">×</button></td></tr>`;
    }).join("");

    const poKnjigama = knjige.map((kn) => [kn, obracun(parovi, kn)]).sort((a, b) => a[1].fale - b[1].fale || b[1].kvota - a[1].kvota);
    const tabKnj = poKnjigama.map(([kn, ob]) => `<tr class="${kn === izbor ? "izabrana" : ""}"><td>${esc(knjiga(kn))}</td>
      <td class="br">${tiket.length - ob.fale}/${tiket.length}</td><td class="br"><b>${ob.fale ? "–" : ob.kvota.toFixed(2)}</b></td>
      <td class="br">${ob.fale ? "–" : evTxt(ob.ev)}</td></tr>`).join("");

    const opcije = `<option value="">Najbolja kvota za svaki par (može biti više odvojenih tiketa)</option>` +
      knjige.map((kn) => `<option value="${kn}" ${kn === izbor ? "selected" : ""}>${esc(knjiga(kn))}</option>`).join("");

    return `
      <div class="tiket-kontrole">
        <label>Kladionica <select id="t-knjiga">${opcije}</select></label>
        <label>Uplata (din) <input id="t-uplata" type="number" min="0" step="50" value="${uplata}"></label>
        <button class="dugme sivo" id="t-kopiraj">Kopiraj tiket</button>
        <button class="dugme sivo" id="t-ocisti">Očisti</button>
      </div>
      ${podeljen ? tabelaPodele(grupe, uplata) : `<div class="kartice">
        <div class="kartica"><span>Parova</span><b>${tiket.length}</b></div>
        <div class="kartica"><span>Ukupna kvota${izbor ? ` (${esc(knjiga(izbor))})` : ""}</span><b>${o.kvota.toFixed(2)}</b></div>
        <div class="kartica"><span>Šansa da prođe</span><b>${pct(o.p)}</b></div>
        <div class="kartica"><span>EV tiketa</span><b>${evTxt(o.ev)}</b></div>
        <div class="kartica"><span>Mogući dobitak</span><b>${Math.round(uplata * o.kvota).toLocaleString("sr-RS")} din</b></div>
        <div class="kartica"><span>Očekivano (prosečno)</span><b class="${o.ev >= 0 ? "W" : "L"}">${o.ev >= 0 ? "+" : ""}${Math.round(uplata * o.ev).toLocaleString("sr-RS")} din</b></div>
      </div>`}
      ${upoz.length ? `<div class="upozorenja">${upoz.map((u) => `<div>⚠ ${esc(u)}</div>`).join("")}</div>` : ""}
      <div class="tabela-wrap"><table><thead><tr><th>Igrač</th><th>Granica</th><th>Strana</th><th class="br">Kvota</th>
        <th class="br">Verovatnoća</th><th class="br">EV para</th><th>Napomena</th><th></th></tr></thead><tbody>${redovi}</tbody></table></div>
      <h3 class="utakmica-naslov">Isti tiket po kladionicama</h3>
      <div class="tabela-wrap uska"><table><thead><tr><th>Kladionica</th><th class="br">Parova</th><th class="br">Ukupna kvota</th>
        <th class="br">EV</th></tr></thead><tbody>${tabKnj}</tbody></table></div>
      <p class="mala">Šansa da prođe = proizvod verovatnoća parova (pretpostavka: parovi su nezavisni, zato ne kombinuj isti meč).
        "Očekivano" je prosek na dugi rok, ne iznos koji ćeš dobiti na ovom tiketu. Celobrojne granice (povraćaj) nisu posebno računate.</p>`;
  }

  function tabelaPodele(grupe, uplata) {
    const red = [...grupe.entries()].map(([kn, ps]) => {
      const ob = obracun(ps, kn);
      return `<tr><td><b>${esc(knjiga(kn))}</b></td><td>${ps.map(({ x }) => esc(ime(x.igrac)) + " " + esc(x.strana) + " " + lin(x.linija)).join("<br>")}</td>
        <td class="br"><b>${ob.kvota.toFixed(2)}</b></td><td class="br">${pct(ob.p)}</td><td class="br">${evTxt(ob.ev)}</td>
        <td class="br">${Math.round(uplata * ob.kvota).toLocaleString("sr-RS")} din</td></tr>`;
    }).join("");
    return `<h3 class="utakmica-naslov">${grupe.size} odvojena tiketa (uplata ${uplata.toLocaleString("sr-RS")} din na svaki)</h3>
      <div class="tabela-wrap"><table><thead><tr><th>Kladionica</th><th>Parovi</th><th class="br">Kvota</th><th class="br">Šansa</th>
        <th class="br">EV</th><th class="br">Mogući dobitak</th></tr></thead><tbody>${red}</tbody></table></div>`;
  }

  function tiketTekst() {
    const parovi = tiket.map((x) => ({ x, st: stanjePara(x) }));
    const izbor = $("#t-knjiga") ? $("#t-knjiga").value : "";
    const o = obracun(parovi, izbor);
    const linije = parovi.map(({ x, st }) => {
      const kv = st.nema ? "–" : (izbor ? st.kvote[izbor] : st.naj && st.naj.kvota) || "–";
      return `${ime(x.igrac)} (${klub(x.tim)}) - ${statNaziv(x.stat)} ${x.strana} ${lin(x.linija)} @ ${kv}`;
    });
    const grupe = izbor ? new Map() : podela(parovi);
    if (grupe.size > 1) {
      return [...grupe.entries()].map(([kn, ps]) => {
        const ob = obracun(ps, kn);
        return `Tiket - ${knjiga(kn)}\n` + ps.map(({ x, st }) => `${ime(x.igrac)} (${klub(x.tim)}) - ${statNaziv(x.stat)} ${x.strana} ${lin(x.linija)} @ ${st.kvote[kn]}`).join("\n") +
          `\nKvota: ${ob.kvota.toFixed(2)} · šansa ${pct(ob.p)}`;
      }).join("\n\n");
    }
    return `Tiket${izbor ? " - " + knjiga(izbor) : ""}\n${linije.join("\n")}\nUkupna kvota: ${o.kvota.toFixed(2)} · šansa ${pct(o.p)}`;
  }

  function tiketTraka() {
    $("#tiket-broj").textContent = tiket.length ? `(${tiket.length})` : "";
    const t = $("#tiket-traka");
    if (!D || !tiket.length || tab === "tiket") { t.hidden = true; return; }
    const parovi = tiket.map((x) => ({ x, st: stanjePara(x) }));
    const kn = najboljaKnjiga(parovi);
    const o = obracun(parovi, kn);
    t.hidden = false;
    t.innerHTML = `<span>Tiket: <b>${tiket.length}</b> par${tiket.length === 1 ? "" : "a"} · ${kn
      ? `kvota <b>${o.kvota.toFixed(2)}</b> (${esc(knjiga(kn))}) · šansa <b>${pct(o.p)}</b>`
      : "parovi su kod različitih kladionica"}</span>
      <button class="dugme" id="traka-otvori">Otvori tiket</button>`;
    $("#traka-otvori").addEventListener("click", () => izaberiTab("tiket"));
  }

  function prikazi() {
    if (!D) return;
    $("#f-glavne-wrap").style.display = tab === "sve" ? "" : "none";
    $("#f-stat").style.display = tab === "projekcije" || tab === "rezultati" ? "none" : "";
    $("#filteri").style.display = tab === "rezultati" || tab === "tiket" ? "none" : "";
    const html = { predlozi: tPredlozi, sve: tSve, projekcije: tProjekcije, rezultati: tRezultati, tiket: tTiket }[tab]();
    $("#sadrzaj").innerHTML = html;
    if (tab === "rezultati") vezaGrafikona();
    $("#sadrzaj").querySelectorAll("tr.red").forEach((tr) => tr.addEventListener("click", () => {
      otvoren = otvoren === tr.dataset.k ? null : tr.dataset.k;
      prikazi();
    }));
    $("#sadrzaj").querySelectorAll("th[data-s]").forEach((th) => th.addEventListener("click", () => {
      const k = th.dataset.s;
      const novo = (st) => ({ kol: k, smer: st.kol === k ? -st.smer : (k === "igrac" || k === "stat" ? 1 : -1) });
      if (tab === "predlozi") {
        sortPred = novo(sortPred);
        localStorage.setItem("kladza_sort_predlozi", JSON.stringify(sortPred));
      } else sortSve = novo(sortSve);
      prikazi();
    }));
    $("#sadrzaj").querySelectorAll("[data-tiket]").forEach((b) => b.addEventListener("click", (e) => {
      e.stopPropagation();
      const v = b.dataset.tiket, i = v.lastIndexOf("|");
      prebaciTiket(v.slice(0, i), v.slice(i + 1));
    }));
    $("#sadrzaj").querySelectorAll("[data-ukloni]").forEach((b) => b.addEventListener("click", () => {
      tiket.splice(Number(b.dataset.ukloni), 1); sacuvajTiket(); prikazi();
    }));
    if (tab === "tiket" && tiket.length) {
      $("#t-knjiga").addEventListener("change", (e) => { localStorage.setItem(LS.knjiga, e.target.value); prikazi(); });
      $("#t-uplata").addEventListener("change", (e) => { localStorage.setItem(LS.uplata, e.target.value || "0"); prikazi(); });
      $("#t-ocisti").addEventListener("click", () => { if (confirm("Obrisati ceo tiket?")) { tiket = []; sacuvajTiket(); prikazi(); } });
      $("#t-kopiraj").addEventListener("click", async () => {
        try { await navigator.clipboard.writeText(tiketTekst()); $("#t-kopiraj").textContent = "Kopirano ✓"; }
        catch (e) { prompt("Kopiraj tekst tiketa:", tiketTekst()); }
      });
    }
    tiketTraka();
  }

  // ---------------- osvežavanje preko Worker-a ----------------
  function status(t, kl = "") { const s = $("#status"); s.textContent = t; s.className = "status " + kl; }

  async function cekajNove(staro) {
    const kraj = Date.now() + CFG.MAX_CEKANJE_MINUTA * 60000;
    const t0 = Date.now();
    while (Date.now() < kraj) {
      await new Promise((r) => setTimeout(r, CFG.PROVERA_SEKUNDI * 1000));
      status(`Prikupljam kvote… ${Math.round((Date.now() - t0) / 1000)} s (obično 2–3 min)`);
      try {
        const n = await ucitaj();
        if (n.generisano !== staro) { D = n; zaglavlje(); popuniFiltere(); prikazi(); return true; }
      } catch (e) { /* stranica se možda baš objavljuje - probaj opet */ }
    }
    return false;
  }

  async function osvezi() {
    if (!CFG.WORKER_URL) return;
    const b = $("#osvezi");
    b.disabled = true;
    status("Pokrećem prikupljanje…");
    try {
      const r = await fetch(CFG.WORKER_URL, { method: "POST" });
      const odg = await r.json().catch(() => ({}));
      if (odg.nedavno) {                 // upravo je osveženo - samo učitaj najnovije
        const n = await ucitaj();
        if (n.generisano !== (D && D.generisano)) { D = n; zaglavlje(); popuniFiltere(); prikazi(); }
        status(odg.poruka, "ok");
        return;
      }
      if (!r.ok || !(odg.pokrenuto || odg.u_toku)) throw new Error(odg.poruka || `HTTP ${r.status}`);
      status(odg.poruka || "Prikupljam kvote…");
      const ok = await cekajNove(D && D.generisano);
      status(ok ? "Osveženo ✓" : "Nove kvote još nisu stigle - probaj ponovo malo kasnije.", ok ? "ok" : "greska");
    } catch (e) {
      status("Osvežavanje nije uspelo: " + e.message, "greska");
    } finally {
      b.disabled = false;
    }
  }

  // ---------------- start ----------------
  function izaberiTab(t) {
    tab = t; otvoren = null;
    document.querySelectorAll(".tabovi button").forEach((x) => x.classList.toggle("aktivan", x.dataset.tab === tab));
    history.replaceState(null, "", "#" + tab);
    prikazi();
    window.scrollTo(0, 0);
  }
  document.querySelectorAll(".tabovi button").forEach((b) => b.addEventListener("click", () => izaberiTab(b.dataset.tab)));
  const pocetni = location.hash.slice(1);
  if (["predlozi", "sve", "projekcije", "rezultati", "tiket"].includes(pocetni)) {
    tab = pocetni;
    document.querySelectorAll(".tabovi button").forEach((x) => x.classList.toggle("aktivan", x.dataset.tab === tab));
  }
  ["#f-utakmica", "#f-stat", "#f-glavne"].forEach((s) => $(s).addEventListener("change", () => { otvoren = null; prikazi(); }));
  $("#f-trazi").addEventListener("input", () => prikazi());
  $("#osvezi").addEventListener("click", osvezi);
  setInterval(() => D && zaglavlje(), 60000);

  (async () => {
    try {
      D = await ucitaj();
    } catch (e) {
      $("#sadrzaj").innerHTML = `<div class="prazno">Podaci još nisu napravljeni (${esc(e.message)}).</div>`;
      return;
    }
    zaglavlje(); popuniFiltere(); prikazi();
    if (CFG.WORKER_URL) {
      $("#osvezi").hidden = false;
      const star = (Date.now() - new Date(D.kvote_prikupljene).getTime()) / 60000;
      if (star > CFG.AUTO_OSVEZI_MINUTA) osvezi();
    }
  })();
})();
