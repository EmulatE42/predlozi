"""
Zvanični EuroLeague podaci: raspored, box score svake odigrane utakmice, pozicije igrača.
Box score-ovi se keširaju (podaci/box/ za tekuću sezonu, podaci/box_<sezona>/ za ranije)
da se ne skidaju svaki put.
"""
import json
import os
import time

import requests

import podesavanja as P

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
PODACI = os.path.join(BASE_DIR, "podaci")
BOX_DIR = os.path.join(PODACI, "box")
POZICIJE_FAJL = os.path.join(PODACI, "pozicije.json")

GAMES_URL = "https://api-live.euroleague.net/v2/competitions/{t}/seasons/{s}/games"
PEOPLE_URL = "https://api-live.euroleague.net/v2/competitions/{t}/seasons/{s}/people"
BOX_URL = "https://live.euroleague.net/api/Boxscore"

_HDR = {"User-Agent": "Mozilla/5.0", "Accept": "application/json"}

POZ = {"Guard": "G", "Forward": "F", "Center": "C"}


def box_dir(sezona=None):
    sezona = sezona or P.SEZONA
    return BOX_DIR if sezona == P.SEZONA else os.path.join(PODACI, f"box_{sezona}")


def _minuti(v):
    """'30:03' -> 30.05, 'DNP'/None -> 0."""
    if not v or ":" not in str(v):
        return 0.0
    m, s = str(v).split(":")[:2]
    try:
        return int(m) + int(s) / 60.0
    except ValueError:
        return 0.0


def raspored(sezona=None):
    """
    Sve utakmice sezone (odigrane i buduće) + imena klubova.
    Vraća (utakmice, klubovi) gde je klubovi: code -> spisak imena (za uparivanje sa kladionicama).
    """
    sezona = sezona or P.SEZONA
    r = requests.get(GAMES_URL.format(t=P.TAKMICENJE, s=sezona), headers=_HDR, timeout=P.TIMEOUT)
    r.raise_for_status()
    out, klubovi = [], {}
    for g in r.json()["data"]:
        loc, road = g["local"], g["road"]
        for c in (loc["club"], road["club"]):
            # prvo kratko ime (za prikaz), pa ostala (za uparivanje sa kladionicama)
            imena = [c["abbreviatedName"], c["name"], c["editorialName"], c["code"], c["tvCode"]]
            klubovi[c["code"]] = list(dict.fromkeys(i for i in imena if i))
        out.append({
            "code": g["gameCode"],
            "round": g["round"],
            "phase": g["phaseType"]["code"],
            "utc": g["utcDate"],
            "played": bool(g["played"]),
            "home": loc["club"]["code"],
            "away": road["club"]["code"],
            "home_score": loc.get("score"),
            "away_score": road.get("score"),
            "dvorana": ((g.get("venue") or {}).get("name") or "").strip().upper() or None,
        })
    out.sort(key=lambda x: x["utc"])
    return out, klubovi


def box_score(code, osvezi=False, sezona=None):
    sezona = sezona or P.SEZONA
    folder = box_dir(sezona)
    os.makedirs(folder, exist_ok=True)
    put = os.path.join(folder, f"{code}.json")
    if os.path.exists(put) and not osvezi:
        with open(put, encoding="utf-8") as f:
            return json.load(f)
    time.sleep(P.PAUZA_IZMEDJU_ZAHTEVA)
    r = requests.get(BOX_URL, params={"gamecode": code, "seasoncode": sezona}, headers=_HDR, timeout=P.TIMEOUT)
    r.raise_for_status()
    d = r.json()
    if not d.get("Live"):   # keširaj samo završene utakmice
        with open(put, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
    return d


def _red(p, g, team):
    home = team == g["home"]
    f2a, f3a, fta = p.get("FieldGoalsAttempted2") or 0, p.get("FieldGoalsAttempted3") or 0, p.get("FreeThrowsAttempted") or 0
    return {
        "game": g["code"], "round": g["round"], "utc": g["utc"],
        "team": team, "opp": g["away"] if home else g["home"], "home": home,
        "min": round(_minuti(p.get("Minutes")), 2),
        "starter": bool(p.get("IsStarter")),
        "PTS": p.get("Points") or 0,
        "REB": p.get("TotalRebounds") or 0,
        "AST": p.get("Assistances") or 0,
        "3PM": p.get("FieldGoalsMade3") or 0,
        "STL": p.get("Steals") or 0,
        "BLK": p.get("BlocksFavour") or 0,
        "TO": p.get("Turnovers") or 0,
        "PIR": p.get("Valuation") or 0,
        # detalji za model (šut, skokovi, lične)
        "FGA2": f2a, "FGM2": p.get("FieldGoalsMade2") or 0,
        "FGA3": f3a, "FGM3": p.get("FieldGoalsMade3") or 0,
        "FTA": fta, "FTM": p.get("FreeThrowsMade") or 0,
        "OREB": p.get("OffensiveRebounds") or 0, "DREB": p.get("DefensiveRebounds") or 0,
        "PF": p.get("FoulsCommited") or 0,
    }


def ucitaj_sve(log=print, sezona=None):
    """
    Vraća (utakmice, klubovi, igraci, logovi):
      utakmice: lista iz raspored()
      klubovi:  code -> imena kluba
      igraci:   kod -> {"ime": "OKOBO, ELIE", "tim": "DUB"}
      logovi:   kod -> lista utakmica igrača po hronologiji
    """
    sezona = sezona or P.SEZONA
    utakmice, klubovi = raspored(sezona)
    odigrane = [g for g in utakmice if g["played"]]
    folder = box_dir(sezona)
    nove = [g for g in odigrane if not os.path.exists(os.path.join(folder, f"{g['code']}.json"))]
    if nove:
        log(f"   EuroLeague {sezona}: skidam {len(nove)} novih box score-ova...")
    igraci, logovi = {}, {}
    for g in odigrane:
        try:
            box = box_score(g["code"], sezona=sezona)
        except Exception as e:  # noqa
            log(f"   ⚠️  box score {g['code']} nije dostupan: {e}")
            continue
        for tim in box.get("Stats", []):
            for p in tim.get("PlayersStats", []):
                pid = (p.get("Player_ID") or "").strip()
                if not pid or not p.get("Player"):
                    continue
                pid = pid.lstrip("P")
                team = (p.get("Team") or "").strip()
                logovi.setdefault(pid, []).append(_red(p, g, team))
                igraci[pid] = {"ime": p["Player"].strip(), "tim": team}
    for l in logovi.values():
        l.sort(key=lambda r: r["utc"])
    return utakmice, klubovi, igraci, logovi


def prosla_sezona(log=print):
    """Logovi prošle sezone (P.PROSLA_SEZONA) - samo kao početna procena učinka. {} ako nije dostupno."""
    if not P.PROSLA_SEZONA:
        return {}
    try:
        return ucitaj_sve(log, P.PROSLA_SEZONA)[3]
    except Exception as e:  # noqa
        log(f"   ⚠️  prošla sezona nije učitana ({e}) - nastavljam bez nje.")
        return {}


def pozicije(log=print):
    """
    Pozicija svakog igrača: kod -> "G" (bek), "F" (krilo), "C" (centar).
    Iz EuroLeague API-ja (tekuća + prošla sezona), sa kešom u podaci/pozicije.json.
    """
    kes = {}
    if os.path.exists(POZICIJE_FAJL):
        with open(POZICIJE_FAJL, encoding="utf-8") as f:
            kes = json.load(f)
    novo = {}
    for sezona in [s for s in (P.PROSLA_SEZONA, P.SEZONA) if s]:   # tekuća pregazi prošlu
        try:
            r = requests.get(PEOPLE_URL.format(t=P.TAKMICENJE, s=sezona), params={"personType": "J", "limit": 2000},
                             headers=_HDR, timeout=P.TIMEOUT)
            r.raise_for_status()
            for x in r.json().get("data", []):
                poz = POZ.get(x.get("positionName"))
                kod = ((x.get("person") or {}).get("code") or "").strip()
                if poz and kod:
                    novo[kod] = poz
        except Exception as e:  # noqa
            log(f"   ⚠️  pozicije za {sezona} nisu učitane ({e}) - koristim keš.")
    if novo:
        kes.update(novo)
        os.makedirs(PODACI, exist_ok=True)
        with open(POZICIJE_FAJL, "w", encoding="utf-8") as f:
            json.dump(kes, f, ensure_ascii=False, sort_keys=True)
    return kes
