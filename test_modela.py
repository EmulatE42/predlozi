"""
Test modela na već odigranim kolima (bez kvota): za svaku utakmicu od kola OD_KOLA nadalje
model predviđa SAMO iz podataka pre te utakmice, pa se poredi sa stvarnim učinkom.

    python test_modela.py              # osnovni izveštaj
    python test_modela.py --ablacija   # koliko pomaže svaki deo modela (isključuje jedan po jedan)
    python test_modela.py --podesi     # traži bolje vrednosti parametara (samo ispisuje, ne menja fajl)
    python test_modela.py --kvote      # na arhivi stvarnih kvota i ishoda: TEZINA_MODELA i MIN_EV

Šta gledati:
  log-skor     manji je bolji - glavna mera (kazni i promašeno očekivanje i pogrešnu širinu raspodele)
  pristrasnost ~0       (model ne precenjuje / ne potcenjuje)
  MAE          manji je bolji; poredi se sa običnim prosekom sezone
  kalibracija  5 brojeva što bliže 0.20 (npr. [0.24, 0.14, ..., 0.24] = raspodela preuska -> povećaj SIRINA_RASPODELE)

Napomena: igrači koji su stvarno izostali sa utakmice se ovde znaju unapred (u pravom radu dolaze
iz liste povreda), pa je test za taj deo malo optimističniji od stvarnosti.
"""
import argparse
import math
import statistics as st
import sys

import arhiva as AR
import euroleague as EL
import model as M
import podesavanja as P

OD_KOLA = 8
STATISTIKE = ["PTS", "REB", "AST", "3PM", "PRA", "PIR"]


def _tiho(_m):
    pass


def ucitaj():
    utakmice, _, _, logovi = EL.ucitaj_sve(_tiho)
    return utakmice, logovi, EL.pozicije(_tiho), EL.prosla_sezona(_tiho)


def oceni(podaci, od_kola=OD_KOLA, do_kola=999, statistike=STATISTIKE):
    utakmice, logovi, poz, prosla = podaci
    M._PROSLA_KES.clear()
    igrali = {}
    for pid, log in logovi.items():
        for r in log:
            if r["min"] > 0:
                igrali.setdefault((r["game"], r["team"]), set()).add(pid)
    lige = {}

    def liga_do(kolo):
        if kolo not in lige:
            lige[kolo] = M.Liga({p: [x for x in l if x["round"] < kolo] for p, l in logovi.items()},
                                utakmice, poz, prosla if P.PROSLA_SEZONA else {})
        return lige[kolo]

    rez = {s: {"bias": [], "mae": [], "mae_prosek": [], "pit": [], "nll": []} for s in statistike}
    min_greska = []
    for pid, log in logovi.items():
        for i, r in enumerate(log):
            pre = log[:i]
            if not (od_kola <= r["round"] <= do_kola) or r["min"] <= 0 \
                    or sum(1 for x in pre if x["min"] >= 3) < 4:
                continue
            liga = liga_do(r["round"])
            tu = igrali.get((r["game"], r["team"]), set())
            tu_o = igrali.get((r["game"], r["opp"]), set())
            ktx = {"tim": r["team"], "opp": r["opp"], "kuca": r["home"], "utc": r["utc"], "game": r["game"],
                   "odsutni": [x for x in liga.rotacija(r["team"], r["utc"]) if x not in tu],
                   "odsutni_opp": [x for x in liga.rotacija(r["opp"], r["utc"]) if x not in tu_o]}
            for s in statistike:
                pr = M.projekcija(liga, pid, pre, s, ktx)
                if pr is None:
                    continue
                stvarno = M.vrednost(r, s)
                prosek = st.mean(M.vrednost(x, s) for x in pre if x["min"] >= 3)
                d = rez[s]
                d["bias"].append(pr["mu"] - stvarno)
                d["mae"].append(abs(pr["mu"] - stvarno))
                d["mae_prosek"].append(abs(prosek - stvarno))
                _, p_manje, p_tacno = M.verovatnoce(pr, stvarno)
                d["pit"].append(p_manje + 0.5 * p_tacno)
                d["nll"].append(-M.log_verovatnoca(pr, stvarno))
            pr = M.projekcija(liga, pid, pre, "PTS", ktx)
            if pr:
                min_greska.append((abs(pr["minuti"] - r["min"]),
                                   abs(st.mean(x["min"] for x in pre if x["min"] >= 3) - r["min"])))
    return rez, min_greska


def skor(rez):
    """Ukupna mera za poređenje: prosečan log-skor preko statistika."""
    return st.mean(st.mean(d["nll"]) for d in rez.values() if d["nll"])


def izvestaj(rez, min_greska, naslov=""):
    print(f"Test na utakmicama od {OD_KOLA}. kola (samo igrači koji su ušli u igru) {naslov}\n")
    print(f"{'stat':5}{'n':>6}{'log-skor':>10}{'pristr.':>9}{'MAE':>7}{'prosek':>8}   kalibracija (idealno 0.20 svuda)")
    for s, d in rez.items():
        pit = d["pit"]
        if not pit:
            continue
        k = [sum(1 for p in pit if a <= p < a + 0.2) / len(pit) for a in (0, 0.2, 0.4, 0.6, 0.8)]
        print(f"{s:5}{len(pit):>6}{st.mean(d['nll']):>10.3f}{st.mean(d['bias']):>+9.2f}{st.mean(d['mae']):>7.2f}"
              f"{st.mean(d['mae_prosek']):>8.2f}   {' '.join(f'{x:.2f}' for x in k)}")
    if min_greska:
        print(f"\nminuti: MAE {st.mean(a for a, _ in min_greska):.2f}  (prosek sezone: {st.mean(b for _, b in min_greska):.2f})")
    print(f"ukupan log-skor: {skor(rez):.4f}")


class Podesavanja:
    """Privremeno promeni parametre u podesavanja.py (vraća stare na izlazu)."""
    def __init__(self, **izmene):
        self.izmene, self.staro = izmene, {}

    def __enter__(self):
        for k, v in self.izmene.items():
            self.staro[k] = getattr(P, k)
            setattr(P, k, v)

    def __exit__(self, *a):
        for k, v in self.staro.items():
            setattr(P, k, v)


ABLACIJA = [
    ("minuti: samo prosek sezone", {"MINUTI_TEZINE": {"sezona": 1.0}}),
    ("minuti: bez uloge starter/klupa", {"UDEO_ULOGE": 0.0}),
    ("minuti: lične greške kao obične", {"FAUL_TEZINA": 1.0}),
    ("minuti: bez očekivane razlike", {"UTICAJ_RAZLIKE": 0.0}),
    ("odmor i putovanje", {"UTICAJ_ODMORA": 0.0}),
    ("novi igrač na istoj poziciji", {"UTICAJ_NOVOG_IGRACA": 0.0}),
    ("rasipanje minuta u raspodeli", {"UTICAJ_RASIPANJA_MINUTA": 0.0}),
    ("učinak: samo sezona", {"UCINAK_TEZINE": {"5": 0.0, "10": 0.0, "sezona": 1.0}}),
    ("prošla sezona", {"PROSLA_SEZONA": ""}),
    ("poeni/trojke iz šuteva", {"UDEO_SUTA": 0.0}),
    ("tempo", {"UTICAJ_TEMPA": 0.0}),
    ("protivnik (odbrana + DvP)", {"UTICAJ_PROTIVNIKA": 0.0}),
    ("DvP po poziciji", {"K_DVP_UTAKMICA": 1e9}),
    ("skokovi strukturno", {"SKOKOVI_STRUKTURNO": False}),
    ("saigrači van sastava", {"UTICAJ_ODSUTNIH": 0.0, "UTICAJ_ODSUTNIH_MIN": 0.0, "K_SA_BEZ": 1e9}),
    ("protivniku fali igrač", {"UTICAJ_ODSUTNIH_PROTIVNIKA": 0.0, "K_SA_BEZ_PROTIVNIK": 1e9}),
    ("(uključi) novi igrač", {"UTICAJ_NOVOG_IGRACA": 1.0}),
    ("(uključi) protivniku fali igrač", {"UTICAJ_ODSUTNIH_PROTIVNIKA": 0.5, "K_SA_BEZ_PROTIVNIK": 30}),
    ("domaći teren", {"UTICAJ_DOMACINA": 0.0}),
]

MREZA = [
    ("SIRINA_RASPODELE", [1.0, 1.1, 1.2, 1.3, 1.4, 1.6]),
    ("MINUTI_TEZINE", [{"3": 0.25, "5": 0.25, "10": 0.2, "sezona": 0.3},
                       {"3": 0.1, "5": 0.2, "10": 0.3, "sezona": 0.4},
                       {"3": 0.4, "5": 0.3, "10": 0.2, "sezona": 0.1},
                       {"3": 0.0, "5": 0.3, "10": 0.3, "sezona": 0.4}]),
    ("UCINAK_TEZINE", [{"5": 0.2, "10": 0.2, "sezona": 0.6}, {"5": 0.1, "10": 0.2, "sezona": 0.7},
                       {"5": 0.3, "10": 0.3, "sezona": 0.4}, {"5": 0.0, "10": 0.0, "sezona": 1.0}]),
    ("UDEO_ULOGE", [0.0, 0.25, 0.5, 0.75]),
    ("FAUL_TEZINA", [0.25, 0.5, 1.0]),
    ("UTICAJ_RAZLIKE", [0.0, 0.5, 1.0, 1.5]),
    ("UTICAJ_ODMORA", [0.0, 0.5, 1.0]),
    ("K_FORMA_MINUTA", [30, 60, 120]),
    ("PRIOR_PROSLA_MINUTA", [100, 300, 600]),
    ("UDEO_SUTA", [0.0, 0.5, 1.0]),
    ("UTICAJ_TEMPA", [0.0, 0.5, 1.0]),
    ("UTICAJ_PROTIVNIKA", [0.0, 0.25, 0.5, 0.75, 1.0]),
    ("K_DVP_UTAKMICA", [5, 10, 20, 1e9]),
    ("UTICAJ_ODSUTNIH", [0.0, 0.25, 0.5, 0.75]),
    ("UTICAJ_ODSUTNIH_MIN", [0.0, 0.3, 0.6, 0.9]),
    ("K_SA_BEZ", [12, 30, 1e9]),
    ("K_SA_BEZ_PROTIVNIK", [8, 30, 1e9]),
    ("UTICAJ_ODSUTNIH_PROTIVNIKA", [0.0, 0.5, 1.0]),
    ("UTICAJ_DOMACINA", [0.0, 0.5, 1.0]),
    ("UTICAJ_RASIPANJA_MINUTA", [0.0, 0.5, 1.0, 1.5]),
    ("SKUPLJANJE_DISPERZIJE", [4, 8, 16, 32]),
]


def kvote():
    """
    Proba na arhivi (podaci/arhiva_SEZONA.json): glavne granice sa poznatim ishodom, kvote iz
    poslednjeg pokretanja pre početka utakmice. Ništa ne menja, samo ispisuje.
    """
    a = AR.ucitaj()
    uzorak = []
    for e in a["granice"].values():
        z, iz = e.get("zadnje"), AR.ishod(e)
        if not (e.get("glavna") and iz and z and z.get("trz")):
            continue
        uzorak.append((e, z, iz))
    n = len(uzorak)
    print(f"Arhiva: {len(a['granice'])} granica, {n} glavnih sa ishodom (igrač je igrao).")
    if n == 0:
        print("Još nema odigranih utakmica u arhivi - pokreći glavni.py pre utakmica, pa ponovo posle njih.")
        return
    if n < 300:
        print(f"⚠️  Mali uzorak ({n}) - rezultati su samo orijentacioni; za odluku treba bar ~300-500 granica.\n")

    # poravnanje sa tržištem kao u analiza.centar_po_statistici: prosečna razlika model-tržište (logit)
    # po danu utakmica i statistici (u pravom radu: po pokretanju)
    def lgt(p):
        p = min(max(p, 1e-4), 1 - 1e-4)
        return math.log(p / (1 - p))

    po_danu = {}
    for e, z, iz in uzorak:
        d = lgt(z["mod"][0] / max(z["mod"][0] + z["mod"][1], 1e-9)) - lgt(z["trz"][0] / max(z["trz"][0] + z["trz"][1], 1e-9))
        po_danu.setdefault(e["utc"][:10], {}).setdefault(e["stat"], []).append(d)
    centar = {}
    for dan, ps in po_danu.items():
        sve = [d for v in ps.values() for d in v]
        g = (sum(sve) + P.K_CENTAR_PRIOR * P.CENTAR_PRIOR) / (len(sve) + P.K_CENTAR_PRIOR)
        for st_, v in ps.items():
            centar[(dan, st_)] = (sum(v) + P.K_CENTRIRANJA_STAT * g) / (len(v) + P.K_CENTRIRANJA_STAT)

    def model_p(e, z, k):
        """(P(više), P(manje), P(tačno)) modela, pomereno ka tržištu za k × centar."""
        v, m, t = z["mod"]
        if not k or v + m <= 0:
            return v, m, t
        u = 1 / (1 + math.exp(-(lgt(v / (v + m)) - k * centar[(e["utc"][:10], e["stat"])])))
        return u * (1 - t), (1 - u) * (1 - t), t

    def nll(w, k=None):
        k = P.CENTRIRANJE if k is None else k
        tot, kk = 0.0, 0
        for e, z, iz in uzorak:
            if iz == "T":
                continue
            mv, mm, _ = model_p(e, z, k)
            pv = w * mv + (1 - w) * z["trz"][0]
            pm = w * mm + (1 - w) * z["trz"][1]
            p = (pv if iz == "V" else pm) / max(pv + pm, 1e-9)
            tot -= math.log(min(max(p, 1e-6), 1 - 1e-6))
            kk += 1
        return tot / kk if kk else float("nan")

    # samo kladionica: verovatnoća direktno iz kvota (bez marže)
    fer_nll = [-math.log(min(max(z["fer"] if iz == "V" else 1 - z["fer"], 1e-6), 1 - 1e-6))
               for e, z, iz in uzorak if iz != "T" and z.get("fer")]
    print("1) TEZINA_MODELA - log-loss (manji je bolji) za VIŠE/MANJE na glavnim granicama:")
    if fer_nll:
        print(f"   samo kvote kladionice (bez marže):  {sum(fer_nll) / len(fer_nll):.4f}")
    rez = []
    for w in [x / 10 for x in range(11)]:
        r = nll(w)
        rez.append((r, w))
        oznaka = "  <- trenutno" if abs(w - P.TEZINA_MODELA) < 1e-9 else ""
        print(f"   TEZINA_MODELA = {w:.1f}:  {r:.4f}{oznaka}")
    najw = min(rez)[1]
    print(f"   najbolje: {najw:.1f}   (sa CENTRIRANJE = {P.CENTRIRANJE})\n")

    def simulacija(w, prag, k=None):
        k = P.CENTRIRANJE if k is None else k
        ulozeno, profit, pog = 0, 0.0, 0
        dani = {}
        for e, z, iz in uzorak:
            mv, mm, mt = model_p(e, z, k)
            fv = w * mv + (1 - w) * z["trz"][0]
            fm = w * mm + (1 - w) * z["trz"][1]
            ft = w * mt + (1 - w) * z["trz"][2]
            kand = []
            if z["kv"]:
                kand.append((fv * z["kv"] + ft - 1, z["kv"], "V"))
            if z["km"]:
                kand.append((fm * z["km"] + ft - 1, z["km"], "M"))
            if not kand:
                continue
            ev, kv, strana = max(kand)
            if ev < prag or kv > P.MAX_KVOTA:
                continue
            if z.get("trz_mu") and abs(z["mu"] - z["trz_mu"]) / max(z["trz_mu"], P.NESLAGANJE_MIN_OSNOVA) > P.MAX_NESLAGANJE:
                continue
            ulozeno += 1
            dan = dani.setdefault(e["utc"][:10], [0, 0.0])
            dan[0] += 1
            if iz == "T":
                continue
            if iz == strana:
                profit += kv - 1
                pog += 1
                dan[1] += kv - 1
            else:
                profit -= 1
                dan[1] -= 1
        simulacija.dani = dani
        return ulozeno, pog, profit

    print("2) MIN_EV - šta bi bilo da se igralo sve iznad praga (ulog 1, poslednja kvota pre početka, uz MAX_NESLAGANJE;")
    print("   ne gleda povrede i MIN_UTAKMICA, pa je uzorak nešto širi od pravih predloga):")
    for w in sorted({P.TEZINA_MODELA, najw}):
        print(f"   TEZINA_MODELA = {w:.1f}")
        print(f"   {'MIN_EV':>8}{'opklada':>9}{'pogodaka':>10}{'profit':>9}{'ROI':>8}")
        for prag in (0.0, 0.02, 0.04, 0.06, 0.08, 0.10, 0.15):
            u, pog, pr = simulacija(w, prag)
            roi = f"{pr / u * 100:+.1f}%" if u else "–"
            oznaka = "  <- trenutno" if abs(prag - P.MIN_EV) < 1e-9 and abs(w - P.TEZINA_MODELA) < 1e-9 else ""
            print(f"   {prag * 100:>7.0f}%{u:>9}{pog:>10}{pr:>+9.2f}{roi:>8}{oznaka}")
        print()
    print(f"3) CENTRIRANJE - poravnanje modela sa tržištem (TEZINA_MODELA = {P.TEZINA_MODELA}, MIN_EV = {P.MIN_EV:.0%}):")
    print(f"   {'CENTR.':>8}{'log-loss':>10}{'opklada':>9}{'profit':>9}{'ROI':>8}   po danima (opklada / profit)")
    for k in (0.0, 0.25, 0.5, 0.75, 1.0):
        u, pog, pr = simulacija(P.TEZINA_MODELA, P.MIN_EV, k)
        roi = f"{pr / u * 100:+.1f}%" if u else "–"
        dani = "  ".join(f"{d[5:]}: {x[0]}/{x[1]:+.1f}" for d, x in sorted(simulacija.dani.items()))
        oznaka = "  <- trenutno" if abs(k - P.CENTRIRANJE) < 1e-9 else ""
        print(f"   {k:>8.2f}{nll(P.TEZINA_MODELA, k):>10.4f}{u:>9}{pr:>+9.2f}{roi:>8}   {dani}{oznaka}")
    print("   (log-loss na malom uzorku nagrađuje CENTRIRANJE = 0 ako su ta kola bila slaba po učinku;")
    print("    gledaj da li je profit stabilan po danima, ne samo zbir)\n")
    print("Napomena: profit na par stotina opklada je pretežno sreća (±1 jedinica po opkladi);")
    print("log-loss u delu 1 je pouzdaniji pokazatelj od ROI-a dok se ne skupi veći uzorak.")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ablacija", action="store_true")
    ap.add_argument("--podesi", action="store_true")
    ap.add_argument("--kvote", action="store_true", help="TEZINA_MODELA i MIN_EV na arhivi stvarnih kvota")
    a = ap.parse_args()
    if a.kvote:
        return kvote()
    podaci = ucitaj()
    rez, mg = oceni(podaci)
    izvestaj(rez, mg)
    osnova = skor(rez)

    if a.ablacija:
        print("\nAblacija: isključuje se jedan deo (ili uključuje, gde piše); pozitivna razlika = model je LOŠIJI posle te promene\n")
        print(f"{'deo modela':38}{'log-skor':>10}{'razlika':>10}   MAE PTS / REB / AST / 3PM")
        for ime, izm in ABLACIJA:
            with Podesavanja(**izm):
                r, _ = oceni(podaci)
            mae = " / ".join(f"{st.mean(r[s]['mae']):.3f}" for s in ("PTS", "REB", "AST", "3PM"))
            print(f"{ime:38}{skor(r):>10.4f}{skor(r) - osnova:>+10.4f}   {mae}", flush=True)

    if a.podesi:
        # podešava se na prvoj polovini test kola, proverava na drugoj (da se ne "nauči šum")
        kola = sorted({x["round"] for l in podaci[1].values() for x in l if x["round"] >= OD_KOLA})
        sredina = kola[len(kola) // 2]
        print(f"\nPodešavanje na kolima {OD_KOLA}-{sredina - 1}, provera na {sredina}-{kola[-1]}\n")
        najbolje = {}
        pre_prov = skor(oceni(podaci, od_kola=sredina)[0])
        trenutno = skor(oceni(podaci, do_kola=sredina - 1)[0])
        for _ in range(2):
            for ime, vrednosti in MREZA:
                for v in vrednosti:
                    if v == getattr(P, ime):
                        continue
                    with Podesavanja(**{ime: v}):
                        s = skor(oceni(podaci, do_kola=sredina - 1)[0])
                    if s < trenutno - 0.0005:
                        trenutno = s
                        setattr(P, ime, v)
                        najbolje[ime] = v
                        print(f"  {ime} = {v}  -> {s:.4f}", flush=True)
        print("\nPredlog izmena:", najbolje or "nema")
        posle = skor(oceni(podaci, od_kola=sredina)[0])
        print(f"provera na kolima {sredina}+: log-skor {pre_prov:.4f} -> {posle:.4f} "
              f"({'bolje' if posle < pre_prov else 'NIJE bolje - ne menjaj'})")

if __name__ == "__main__":
    sys.exit(main())
