"""
Spaja sve: uparene kvote + model + povrede -> redovi za stranicu i preporuke.
"""
import math
from datetime import datetime, timedelta, timezone

import model as M
import podesavanja as P


def _iso_u_dt(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def povrede_po_igracu(povrede, uparivac, igraci):
    """Dunkest lista -> {pid: {"povredjen", "sansa"}}."""
    out = {}
    for p in povrede:
        kod = uparivac.klub(p.get("tim_naziv")) or uparivac.klub(p.get("tim"))
        kandidati = uparivac.po_timu.get(kod, []) if kod else list(igraci)
        ime = f"{p['ime']} {p['prezime']}"
        ocene = sorted(((uparivac._skor(ime, igraci[pid]["ime"]), pid) for pid in kandidati), reverse=True)
        if ocene and ocene[0][0] >= 2.3 and (len(ocene) == 1 or ocene[1][0] < ocene[0][0] - 0.15):
            out[ocene[0][1]] = {"povredjen": p["povredjen"], "sansa": p["sansa"]}
    return out


def sledece_utakmice(utakmice, sada=None):
    """Neodigrane utakmice narednog kola (sve u roku od 4 dana od prve sledeće)."""
    sada = sada or datetime.now(timezone.utc)
    buduce = [g for g in utakmice if not g["played"] and _iso_u_dt(g["utc"]) > sada]
    if not buduce:
        return []
    t0 = _iso_u_dt(buduce[0]["utc"])
    return [g for g in buduce if _iso_u_dt(g["utc"]) <= t0 + timedelta(days=4)]


def _tim_igraca(pid, g, igraci):
    tim = igraci[pid]["tim"]
    if tim in (g["home"], g["away"]):
        return tim
    return g["home"]


def _odsutni(liga, tim, utc, povr, igraci):
    """
    Igrači iz rotacije tima koji (verovatno) neće igrati: povređeni / šansa < 50% (Dunkest),
    oni koji su propustili poslednje 3 utakmice tima i oni koji su u međuvremenu promenili tim.
    """
    rot = liga.rotacija(tim, utc)
    poslednje = liga._tg_pre(tim, utc)[-3:]
    out = []
    for x in rot:
        pv = povr.get(x, {})
        sansa = pv.get("sansa")
        upitan = pv.get("povredjen") or (sansa is not None and sansa < 0.5)
        propustio = len(poslednje) == 3 and all(x not in t["igraci"] for t in poslednje)
        otisao = igraci.get(x, {}).get("tim") not in (None, tim)
        if upitan or propustio or otisao:
            out.append(x)
    return out


def kontekst(liga, g, tim, povr, igraci):
    kuca = tim == g["home"]
    opp = g["away"] if kuca else g["home"]
    return {"tim": tim, "opp": opp, "kuca": kuca, "utc": g["utc"], "game": g["code"],
            "odsutni": _odsutni(liga, tim, g["utc"], povr, igraci),
            "odsutni_opp": _odsutni(liga, opp, g["utc"], povr, igraci)}


def _info(proj, igraci):
    """Razlaganje modela za prikaz (šifre igrača -> imena)."""
    info = dict(proj["info"])
    for k in ("odsutni_saigraci", "odsutni_protivnici"):
        if k in info:
            info[k] = [igraci.get(x, {}).get("ime", x) for x in info[k]]
    return {"faktori": proj["faktori"], **info}


def _pogodci(vrednosti, linija):
    return sum(1 for v in vrednosti if v > linija), len(vrednosti)


def _ispod(vrednosti, linija):
    return sum(1 for v in vrednosti if v < linija), len(vrednosti)


def trzisno_ocekivanje(proj, parovi):
    """
    Iz dvostranih kvota (linija, fer P(više)) izračuna očekivanje koje 'tržište veruje',
    uz isti oblik raspodele kao model. Vraća prosek preko svih linija ili None.
    """
    if not parovi:
        return None
    odnos = proj["var"] / proj["mu"] if proj["raspodela"] == "nb" and proj["mu"] > 0 else None
    ocene = []
    for linija, fer in parovi:
        lo, hi = -20.0 if proj["raspodela"] == "normalna" else 0.01, linija * 3 + 15
        for _ in range(50):
            mid = (lo + hi) / 2
            q = dict(proj, mu=mid, var=(mid * odnos if odnos else proj["var"]))
            pv, _, pt = M.verovatnoce(q, linija)
            if pv / max(1 - pt, 1e-9) < fer:
                lo = mid
            else:
                hi = mid
        ocene.append((lo + hi) / 2)
    return sum(ocene) / len(ocene)


def napravi_redove(uparene, utakmice, igraci, logovi, liga, povr):
    po_kodu = {g["code"]: g for g in utakmice}
    # (igrač, utakmica, stat) -> linija -> kladionica -> kvote
    grupe = {}
    for p in uparene:
        lin = grupe.setdefault((p["pid"], p["game"], p["stat"]), {}).setdefault(p["linija"], {})
        b = lin.setdefault(p["kladionica"], {"vise": None, "manje": None, "par": None})
        # ista kladionica može dati i liniju 7.5 i stepenicu 8+ -> zadrži najbolju kvotu po strani,
        # a dvostrani par (za uklanjanje marže) pamti posebno
        if p["vise"]:
            b["vise"] = max(b["vise"] or 0, p["vise"])
        if p["manje"]:
            b["manje"] = max(b["manje"] or 0, p["manje"])
        if p["vise"] and p["manje"]:
            b["par"] = [p["vise"], p["manje"]]

    redovi = []
    for (pid, game, stat), linije in grupe.items():
        g = po_kodu[game]
        tim = _tim_igraca(pid, g, igraci)
        ktx = kontekst(liga, g, tim, povr, igraci)
        kuca, opp = ktx["kuca"], ktx["opp"]
        log = logovi.get(pid, [])
        proj = M.projekcija(liga, pid, log, stat, ktx)
        if not proj:
            continue

        # fer verovatnoće (bez marže) sa svih dvostranih linija -> tržišno očekivanje
        parovi = []
        for linija, knjige in linije.items():
            for b in knjige.values():
                if b["par"]:
                    iv, im = 1 / b["par"][0], 1 / b["par"][1]
                    parovi.append((linija, iv / (iv + im)))
        mu_trz = trzisno_ocekivanje(proj, parovi)
        proj_trz = None
        neslaganje = None
        if mu_trz is not None:
            neslaganje = (proj["mu"] - mu_trz) / max(mu_trz, P.NESLAGANJE_MIN_OSNOVA)
            odnos = proj["var"] / proj["mu"] if proj["raspodela"] == "nb" and proj["mu"] > 0 else None
            proj_trz = dict(proj, mu=mu_trz, var=(mu_trz * odnos if odnos else proj["var"]))

        igrane = [r for r in log if r["min"] > 0]
        vred = [M.vrednost(r, stat) for r in igrane]
        pov = povr.get(pid, {})
        sansa = pov.get("sansa")
        upitan = pov.get("povredjen") or (sansa is not None and sansa < 0.5)

        for linija, knjige in linije.items():
            pv, pm, pt = M.verovatnoce(proj, linija)
            # tržišna verovatnoća VIŠE direktno sa ove granice (bez marže), prosek kladionica sa obe strane
            fer_ove = [(1 / b["par"][0]) / (1 / b["par"][0] + 1 / b["par"][1]) for b in knjige.values() if b["par"]]
            fer_vise = sum(fer_ove) / len(fer_ove) if fer_ove else None
            tv = tm = tt = None
            if proj_trz:
                tv, tm, tt = M.verovatnoce(proj_trz, linija)
            naj_v = max(((b["vise"], k) for k, b in knjige.items() if b["vise"]), default=(None, None))
            naj_m = max(((b["manje"], k) for k, b in knjige.items() if b["manje"]), default=(None, None))

            redovi.append({
                "pid": pid, "igrac": igraci[pid]["ime"], "tim": tim, "opp": opp, "kuca": kuca,
                "game": game, "utc": g["utc"], "stat": stat, "linija": linija,
                "glavna": any(b["par"] for b in knjige.values()),
                "knjige": {k: {"vise": b["vise"], "manje": b["manje"]} for k, b in knjige.items()},
                "model": {"mu": round(proj["mu"], 2), "minuti": round(proj["minuti"], 1), "n": proj["n"],
                          "vise": round(pv, 4), "manje": round(pm, 4), "tacno": round(pt, 4),
                          **_info(proj, igraci)},
                "trziste_mu": round(mu_trz, 2) if mu_trz is not None else None,
                "neslaganje": round(neslaganje, 3) if neslaganje is not None else None,
                "trziste_vise": round(tv, 4) if tv is not None else None,
                "trziste_p": {"vise": round(tv, 4), "manje": round(tm, 4), "tacno": round(tt, 4)} if tv is not None else None,
                "fer_vise": round(fer_vise, 4) if fer_vise is not None else None,
                "najbolja_vise": {"kvota": naj_v[0], "kladionica": naj_v[1]} if naj_v[0] else None,
                "najbolja_manje": {"kvota": naj_m[0], "kladionica": naj_m[1]} if naj_m[0] else None,
                # za drugi prolaz (posle poravnanja sa tržištem), brišu se pre upisa
                "_p": (pv, pm, pt, tv, tm, tt), "_upitan": upitan, "_n": proj["n"],
                "pogodci": {"sezona": _pogodci(vred, linija), "poslednjih5": _pogodci(vred[-5:], linija),
                            "protiv": _pogodci([M.vrednost(r, stat) for r in igrane if r["opp"] == opp], linija)},
                # koliko puta je bio ISPOD linije (za predlog MANJE; kod cele linije "tačno" nije ni jedno ni drugo)
                "ispod": {"sezona": _ispod(vred, linija), "poslednjih5": _ispod(vred[-5:], linija)},
                "poslednje": [{"v": M.vrednost(r, stat), "opp": r["opp"], "min": round(r["min"]),
                               "kolo": r["round"], "kuca": r["home"]} for r in igrane[-10:]],
                "povreda": {"povredjen": bool(pov.get("povredjen")), "sansa": sansa} if pov else None,
            })

    centar = centar_po_statistici(redovi)
    for r in redovi:
        _preporuka(r, centar.get(r["stat"], centar["_sve"]))
    redovi.sort(key=lambda r: (r["preporuka"] is None, -(r["ev"] or -9)))
    return redovi


def _logit(p):
    p = min(max(p, 1e-4), 1 - 1e-4)
    return math.log(p / (1 - p))


def _uslovno_vise(v, m):
    """P(više | nije tačno na granici)."""
    return v / (v + m) if v + m > 0 else 0.5


def centar_po_statistici(redovi):
    """
    Prosečna razlika model - tržište (logit P(više), bez povraćaja) na glavnim granicama ovog pokretanja,
    po statistici, skupljena ka proseku svih statistika, a on ka CENTAR_PRIOR kad je granica malo.
    """
    po_stat = {}
    for r in redovi:
        pv, pm, _, tv, tm, _ = r["_p"]
        if r["glavna"] and tv is not None and pv + pm > 0 and tv + tm > 0:
            d = _logit(_uslovno_vise(pv, pm)) - _logit(_uslovno_vise(tv, tm))
            po_stat.setdefault(r["stat"], []).append(d)
    sve = [d for v in po_stat.values() for d in v]
    g = (sum(sve) + P.K_CENTAR_PRIOR * P.CENTAR_PRIOR) / (len(sve) + P.K_CENTAR_PRIOR)
    out = {s: (sum(v) + P.K_CENTRIRANJA_STAT * g) / (len(v) + P.K_CENTRIRANJA_STAT) for s, v in po_stat.items()}
    out["_sve"] = g
    return out


def _preporuka(r, centar):
    """Drugi prolaz: poravnanje modela sa tržištem, konačna verovatnoća, EV i predlog."""
    pv, pm, pt, tv, tm, tt = r.pop("_p")
    upitan, n = r.pop("_upitan"), r.pop("_n")
    pomak = P.CENTRIRANJE * centar if tv is not None else 0.0
    if pomak and pv + pm > 0:
        # pomeri P(više | nije tačno) u logit za -pomak, zadrži P(tačno)
        u = 1 / (1 + math.exp(-(_logit(_uslovno_vise(pv, pm)) - pomak)))
        pv, pm = u * (1 - pt), (1 - u) * (1 - pt)
    r["model"]["vise_poravnato"] = round(pv, 4)
    r["centar"] = round(pomak, 3)
    if tv is not None:
        w = P.TEZINA_MODELA
        f_vise, f_manje, f_t = w * pv + (1 - w) * tv, w * pm + (1 - w) * tm, w * pt + (1 - w) * tt
    else:
        f_vise, f_manje, f_t = pv, pm, pt
    naj_v, naj_m = r["najbolja_vise"], r["najbolja_manje"]
    ev_v = f_vise * naj_v["kvota"] + f_t - 1 if naj_v else None
    ev_m = f_manje * naj_m["kvota"] + f_t - 1 if naj_m else None

    preporuka, ev, odbijeno = None, None, []
    kandidati = [c for c in (("VIŠE", ev_v, naj_v), ("MANJE", ev_m, naj_m)) if c[1] is not None]
    if kandidati:
        strana, ev, naj = max(kandidati, key=lambda c: c[1])
        if ev >= P.MIN_EV:
            # zašto granica sa dovoljnom vrednošću ipak nije predlog
            if naj["kvota"] > P.MAX_KVOTA:
                odbijeno.append("kvota")
            if upitan:
                odbijeno.append("povreda")
            if n < P.MIN_UTAKMICA:
                odbijeno.append("malo_utakmica")
            if tv is None:
                odbijeno.append("nema_trzista")
            elif abs(r["neslaganje"]) > P.MAX_NESLAGANJE:
                odbijeno.append("neslaganje")
            if P.SAMO_GLAVNE and not r["glavna"]:
                odbijeno.append("sporedna")
            if not odbijeno:
                preporuka = strana
    r.update({
        "konacno": {"vise": round(f_vise, 4), "manje": round(f_manje, 4)},
        "ev_vise": round(ev_v, 4) if ev_v is not None else None,
        "ev_manje": round(ev_m, 4) if ev_m is not None else None,
        "preporuka": preporuka, "ev": round(ev, 4) if ev is not None else None, "odbijeno": odbijeno,
    })


def projekcije(utakmice_kola, igraci, logovi, liga, povr):
    """Projekcije za igrače narednog kola (i bez kvota) - 'fer linije'."""
    out = []
    for g in utakmice_kola:
        for tim, opp, kuca in ((g["home"], g["away"], True), (g["away"], g["home"], False)):
            ktx = kontekst(liga, g, tim, povr, igraci)
            # poslednje 3 utakmice tima (po kodu utakmice) da bi se izbacili igrači koji više nisu tu
            for pid, info in igraci.items():
                if info["tim"] != tim:
                    continue
                log = logovi.get(pid, [])
                igrao = [r for r in log if r["min"] >= P.MIN_MINUTA_ZA_UTAKMICU]
                if len(igrao) < 3 or sum(r["min"] for r in igrao[-5:]) / len(igrao[-5:]) < 12:
                    continue
                red = {"pid": pid, "igrac": info["ime"], "tim": tim, "opp": opp, "kuca": kuca,
                       "game": g["code"], "utc": g["utc"], "stat": {}}
                for stat in ("PTS", "REB", "AST", "3PM", "PRA", "PIR"):
                    proj = M.projekcija(liga, pid, log, stat, ktx)
                    if proj:
                        red["stat"][stat] = {"mu": round(proj["mu"], 1), "fer": M.fer_linija(proj)}
                red["minuti"] = round(M.projekcija(liga, pid, log, "PTS", ktx)["minuti"], 1)
                pov = povr.get(pid)
                red["povreda"] = pov
                out.append(red)
    out.sort(key=lambda r: (r["utc"], r["game"], not r["kuca"], -r["stat"].get("PTS", {}).get("mu", 0)))
    return out

