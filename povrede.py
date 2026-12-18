"""
Povrede i verovatnoća da igrač igra - iz EuroLeague Fantasy (Dunkest) API-ja.
Opciono: radi samo ako postoji token (env FANTASY_TOKEN ili fajl token.txt pored ovog fajla).
Ako tokena nema, aplikacija radi i bez ovoga.
"""
import os
import re

import requests

import podesavanja as P

API = "https://fantaking-api.dunkest.com/api/v1"
LEAGUE_ID = 10
BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def _token():
    t = (os.environ.get("FANTASY_TOKEN") or "").strip()
    if not t:
        put = os.path.join(BASE_DIR, "token.txt")
        if os.path.exists(put):
            t = open(put, encoding="utf-8").read().strip()
    if not t:
        # lokalno: pozajmi token iz fantasy skripte u roditeljskom folderu, ako postoji
        put = os.path.join(os.path.dirname(BASE_DIR), "glavni.py")
        if os.path.exists(put):
            m = re.search(r'^TOKEN\s*=\s*["\'](.+?)["\']', open(put, encoding="utf-8").read(), re.M)
            if m:
                t = m.group(1).strip()
    if t.lower().startswith("bearer "):
        t = t[7:].strip()
    return t


def ucitaj(log=print):
    """
    Vraća listu {"ime", "prezime", "tim" (skraćenica Dunkest-a), "povredjen", "sansa"} ili [] ako nema tokena.
    "sansa" je verovatnoća da igra (0-1).
    """
    tok = _token()
    if not tok:
        log("   Povrede: nema FANTASY_TOKEN - preskačem (aplikacija radi i bez toga).")
        return []
    h = {
        "Accept": "application/json", "User-Agent": "Mozilla/5.0",
        "Origin": "https://euroleaguefantasy.euroleaguebasketball.net",
        "Authorization": f"Bearer {tok}",
    }
    try:
        cfg = requests.get(f"{API}/leagues/{LEAGUE_ID}/config", headers=h, timeout=P.TIMEOUT)
        cfg.raise_for_status()
        cfg = cfg.json()["data"]
        md = cfg["current_matchday"]["id"]
        lista = cfg["current_players_list_id"]
        out, strana = [], 1
        while True:
            r = requests.get(f"{API}/players-lists/{lista}/matchdays/{md}/players",
                             params={"per_page": 100, "page": strana}, headers=h, timeout=P.TIMEOUT)
            r.raise_for_status()
            d = r.json()
            for p in d.get("data", []):
                out.append({
                    "ime": p.get("first_name") or "",
                    "prezime": p.get("last_name") or "",
                    "tim": (p.get("team") or {}).get("abbreviation"),
                    "tim_naziv": (p.get("team") or {}).get("name"),
                    "povredjen": bool(p.get("is_injured")),
                    "sansa": p.get("probability_of_playing"),
                })
            if not (d.get("links") or {}).get("next"):
                break
            strana += 1
        n = sum(1 for p in out if p["povredjen"] or (p["sansa"] is not None and p["sansa"] < 1))
        log(f"   Povrede: {len(out)} igrača, {n} povređenih ili upitnih.")
        return out
    except Exception as e:  # noqa
        log(f"   ⚠️  Povrede nisu učitane ({e}) - nastavljam bez njih.")
        return []
