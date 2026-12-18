"""
Test modela na već odigranim kolima (bez kvota): za svaku utakmicu od kola OD_KOLA nadalje
model predviđa SAMO iz podataka pre te utakmice, pa se poredi sa stvarnim učinkom.

    python test_modela.py              # osnovni izveštaj
    python test_modela.py --ablacija   # koliko pomaže svaki deo modela (isključuje jedan po jedan)
    python test_modela.py --podesi     # traži bolje vrednosti parametara (samo ispisuje, ne menja fajl)

Šta gledati:
  log-skor     manji je bolji - glavna mera (kazni i promašeno očekivanje i pogrešnu širinu raspodele)
  pristrasnost ~0       (model ne precenjuje / ne potcenjuje)
  MAE          manji je bolji; poredi se sa običnim prosekom sezone
  kalibracija  5 brojeva što bliže 0.20 (npr. [0.24, 0.14, ..., 0.24] = raspodela preuska -> povećaj SIRINA_RASPODELE)

Napomena: igrači koji su stvarno izostali sa utakmice se ovde znaju unapred (u pravom radu dolaze
iz liste povreda), pa je test za taj deo malo optimističniji od stvarnosti.
"""
import argparse
import statistics as st
import sys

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


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ablacija", action="store_true")
    ap.add_argument("--podesi", action="store_true")
    a = ap.parse_args()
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
