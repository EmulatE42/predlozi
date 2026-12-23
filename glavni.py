"""
Evroliga - predlozi za klađenje na igrače (više/manje).

Pokretanje:
    python glavni.py                 # prikupi sve i napravi stranicu u _site/
    python glavni.py --otvori        # ... i otvori je u browseru (lokalni server)
    python glavni.py --samo meridian,merkur   # samo neke kladionice

Koraci:
    1. EuroLeague raspored + box score-ovi (keširani u podaci/box/)
    2. povrede (EuroLeague Fantasy, ako postoji FANTASY_TOKEN)
    3. kvote sa svih kladionica (paralelno)
    4. uparivanje imena -> model -> preporuke
    5. praćenje rezultata ranijih preporuka + arhiva glavnih granica (podaci/arhiva_SEZONA.json)
    6. _site/data.json + statični fajlovi iz web/
"""
import argparse
import json
import os
import shutil
import sys
import time
from datetime import datetime, timezone

import analiza as A
import euroleague as EL
import kladionice as K
import model as M
import podesavanja as P
import povrede as POV
import arhiva as AR
import pracenje as PR
from uparivanje import Uparivac

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.join(BASE_DIR, "web")
SITE = os.path.join(BASE_DIR, "_site")


def log(m):
    print(m, flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--otvori", action="store_true", help="otvori stranicu u browseru")
    ap.add_argument("--samo", default="", help="samo ove kladionice, npr. meridian,merkur")
    a = ap.parse_args()
    if a.samo:
        izbor = {x.strip() for x in a.samo.split(",")}
        for k in P.KLADIONICE:
            P.KLADIONICE[k] = k in izbor

    t0 = time.time()
    log("1) EuroLeague podaci...")
    utakmice, klubovi, igraci, logovi = EL.ucitaj_sve(log)
    odigrano = sum(1 for g in utakmice if g["played"])
    log(f"   {odigrano} odigranih utakmica, {len(igraci)} igrača.")
    pozicije = EL.pozicije(log)
    prosla = EL.prosla_sezona(log)
    log(f"   pozicije: {len(pozicije)} igrača, prošla sezona ({P.PROSLA_SEZONA or '-'}): {len(prosla)} igrača.")
    liga = M.Liga(logovi, utakmice, pozicije, prosla)

    log("2) Povrede...")
    povrede = POV.ucitaj(log)

    log("3) Kvote...")
    t_kvote = datetime.now(timezone.utc)
    ponude, status = K.prikupi_sve(log)

    log("4) Uparivanje i model...")
    U = Uparivac(utakmice, klubovi, igraci, logovi)
    uparene = U.upari(ponude)
    log(f"   upareno {len(uparene)} od {len(ponude)} kvota.")
    povr = A.povrede_po_igracu(povrede, U, igraci)
    redovi = A.napravi_redove(uparene, utakmice, igraci, logovi, liga, povr)
    preporuke = [r for r in redovi if r["preporuka"]]
    log(f"   {len(redovi)} linija, {len(preporuke)} preporuka.")
    kolo = A.sledece_utakmice(utakmice)
    proj = A.projekcije(kolo, igraci, logovi, liga, povr)

    log("5) Praćenje...")
    pr = PR.azuriraj(PR.ucitaj(), redovi, utakmice, logovi)
    PR.sacuvaj(pr)
    saz = PR.sazetak(pr)
    log(f"   do sada: {saz['pogodaka']}-{saz['promasaja']}, profit {saz['profit']:+.2f} j.")
    arh = AR.azuriraj(AR.ucitaj(), redovi, utakmice, logovi)
    AR.sacuvaj(arh)
    saz_arh = AR.sazetak(arh)
    log(f"   arhiva: {saz_arh['ukupno']} granica, {saz_arh['sa_ishodom']} sa ishodom.")

    log("6) Stranica...")
    if os.path.exists(SITE):
        shutil.rmtree(SITE)
    shutil.copytree(WEB, SITE)
    # verzija u adresama skripti/stila, da browser (i GitHub Pages) ne služi staru verziju iz keša
    v = str(int(time.time()))
    put_index = os.path.join(SITE, "index.html")
    with open(put_index, encoding="utf-8") as f:
        html = f.read()
    for ime in ("app.js", "config.js", "style.css"):
        html = html.replace(f'"{ime}"', f'"{ime}?v={v}"')
    with open(put_index, "w", encoding="utf-8") as f:
        f.write(html)
    podaci = {
        "generisano": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "kvote_prikupljene": t_kvote.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "trajanje_s": round(time.time() - t0, 1),
        "sezona": P.SEZONA,
        "odigrano_utakmica": odigrano,
        "kladionice": {k: {**v, "naziv": K.NAZIVI[k]} for k, v in status.items()},
        "statistike": P.STATISTIKE,
        "podesavanja": {"tezina_modela": P.TEZINA_MODELA, "min_ev": P.MIN_EV, "max_kvota": P.MAX_KVOTA,
                        "max_neslaganje": P.MAX_NESLAGANJE, "centriranje": P.CENTRIRANJE,
                        "min_utakmica": P.MIN_UTAKMICA},
        "utakmice": [{"game": g["code"], "utc": g["utc"], "home": g["home"], "away": g["away"],
                      "round": g["round"]} for g in kolo],
        "klubovi": {k: v for k, v in klubovi.items()},
        "redovi": redovi,
        "projekcije": proj,
        "pracenje": saz,
        "arhiva": saz_arh,
        "neupareni": U.neupareni,
    }
    with open(os.path.join(SITE, "data.json"), "w", encoding="utf-8") as f:
        json.dump(podaci, f, ensure_ascii=False, separators=(",", ":"))
    log(f"✅ Gotovo za {time.time() - t0:.0f}s -> {SITE}")

    if a.otvori:
        otvori()


def otvori(port=8765):
    import functools
    import http.server
    import threading
    import webbrowser
    class BezKesa(http.server.SimpleHTTPRequestHandler):
        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    h = functools.partial(BezKesa, directory=SITE)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", port), h)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{port}/"
    log(f"🌐 {url}  (Ctrl+C za kraj)")
    webbrowser.open(url)
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        srv.shutdown()


if __name__ == "__main__":
    sys.exit(main())
