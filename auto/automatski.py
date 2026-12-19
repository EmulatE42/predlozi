"""
Automatsko pokretanje na Mac-u (i kad je zaklopljen):
  1. sačeka mrežu (posle buđenja Wi-Fi-ju treba par sekundi)
  2. pokrene glavni.py (kvote sa tvog Mac-a -> nema Meridian 403)
  3. pošalje gotovu stranicu (_site/) na granu `stranica` -> GitHub je objavi na Pages
     (grana uvek ima samo 1 commit, pa repo ne raste)
  4. jednom dnevno sačuva podaci/ (praćenje, arhiva, keš) u granu main
  5. proveri da su zakazana buđenja Mac-a (pmset) za sve planirane termine

Termini se prave iz zvaničnog rasporeda EuroLeague (auto/raspored.json): za svaki dan sa utakmicom
pokretanje u PRVI_SAT:00 i zatim svaki pun sat, sve dok ne počne prva utakmica tog dana.
Pokreće ga launchd (~/Library/LaunchAgents/rs.kladza.auto.plist) samo u tim terminima.
Ručno:
    .venv/bin/python auto/automatski.py              # sve, kao automatski
    .venv/bin/python auto/automatski.py --proba      # bez git-a (samo glavni.py i zakazivanje buđenja)
    .venv/bin/python auto/automatski.py --planiraj   # samo napravi/ispiši raspored termina (5 kola)
Novi raspored (posle 5 kola ili kad EuroLeague pomeri utakmice): sudo sh auto/instaliraj.sh
Dnevnik: auto/dnevnik.log
"""
import argparse
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone

# Lokalno vreme (Beograd). Kvote za igrače izlaze na dan utakmice.
PRVI_SAT = 9                  # prvo pokretanje na dan utakmice
BROJ_KOLA = 5                 # za koliko narednih kola se pravi raspored
TOLERANCIJA_MIN = 50          # launchd pokretanje koje kasni (Mac spavao) važi još ovoliko minuta posle termina
# Mac se budi 15 s POSLE termina: launchd tada vidi propušten termin i odmah pokrene skriptu.
# (Buđenje pre termina ne valja: tiho buđenje traje ~45 s, pa Mac zaspi pre nego što termin dođe.)
BUDJENJE_POSLE_SEK = 15

AUTO = os.path.dirname(os.path.abspath(__file__))
KLADZA = os.path.dirname(AUTO)
PYTHON = os.path.join(KLADZA, ".venv", "bin", "python")
SITE = os.path.join(KLADZA, "_site")
DNEVNIK = os.path.join(AUTO, "dnevnik.log")
PECAT_PODACI = os.path.join(AUTO, ".podaci_poslati")
RASPORED = os.path.join(AUTO, "raspored.json")
GIT = "/usr/bin/git"
PMSET = "/usr/bin/pmset"
GRANA_STRANICE = "stranica"


def log(m):
    red = f"{datetime.now():%Y-%m-%d %H:%M:%S}  {m}"
    print(red, flush=True)
    with open(DNEVNIK, "a", encoding="utf-8") as f:
        f.write(red + "\n")


def skrati_dnevnik(max_redova=3000):
    if not os.path.exists(DNEVNIK):
        return
    with open(DNEVNIK, encoding="utf-8") as f:
        redovi = f.readlines()
    if len(redovi) > max_redova:
        with open(DNEVNIK, "w", encoding="utf-8") as f:
            f.writelines(redovi[-max_redova:])


def sh(args, cwd=None, proveri=True):
    r = subprocess.run(args, cwd=cwd, capture_output=True, text=True)
    if proveri and r.returncode != 0:
        raise RuntimeError(f"{' '.join(args[:3])}...: {(r.stderr or r.stdout).strip()[-400:]}")
    return r


def cekaj_mrezu(sekundi=120):
    kraj = time.time() + sekundi
    while time.time() < kraj:
        try:
            socket.create_connection(("github.com", 443), timeout=5).close()
            return True
        except OSError:
            time.sleep(5)
    return False


def git(*args, cwd=KLADZA, proveri=True):
    return sh([GIT, *args], cwd=cwd, proveri=proveri)


def posalji_stranicu():
    """_site/ -> grana `stranica` kao jedan jedini commit (force push), bez diranja tvog radnog foldera."""
    url = git("remote", "get-url", "origin").stdout.strip()
    ime = git("config", "user.name", proveri=False).stdout.strip() or "kladza-mac"
    mejl = git("config", "user.email", proveri=False).stdout.strip() or "kladza@localhost"
    tmp = tempfile.mkdtemp(prefix="kladza_stranica_")
    try:
        shutil.copytree(SITE, tmp, dirs_exist_ok=True)
        # GitHub pokreće workflow iz fajla koji je u push-ovanom commit-u, pa i ova grana mora da ga ima
        shutil.copytree(os.path.join(KLADZA, ".github"), os.path.join(tmp, ".github"), dirs_exist_ok=True)
        git("init", "-q", "-b", GRANA_STRANICE, cwd=tmp)
        git("add", "-A", cwd=tmp)
        git("-c", f"user.name={ime}", "-c", f"user.email={mejl}", "commit", "-q", "-m",
            f"Stranica {datetime.now():%Y-%m-%d %H:%M}", cwd=tmp)
        git("push", "-q", "-f", url, f"{GRANA_STRANICE}:{GRANA_STRANICE}", cwd=tmp)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def posalji_podatke():
    """Jednom dnevno: podaci/ u granu main (samo ti fajlovi; ostale tvoje izmene se ne diraju)."""
    danas = f"{datetime.now():%Y-%m-%d}"
    if os.path.exists(PECAT_PODACI) and open(PECAT_PODACI).read().strip() == danas:
        return "već poslato danas"
    grana = git("rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    if grana != "main":
        return f"preskočeno (trenutna grana je {grana}, ne main)"
    git("add", "podaci")
    if git("diff", "--cached", "--quiet", "--", "podaci", proveri=False).returncode == 0:
        return "nema izmena"
    git("commit", "-q", "-m", f"Podaci {danas}", "--", "podaci")
    git("push", "-q", "origin", "main")
    with open(PECAT_PODACI, "w") as f:
        f.write(danas)
    return "poslato"


def planiraj(broj_kola=BROJ_KOLA):
    """Iz rasporeda EuroLeague napravi termine za naredna kola i sačuva ih u auto/raspored.json."""
    sys.path.insert(0, KLADZA)
    import euroleague as EL
    utakmice, _ = EL.raspored()
    sada = datetime.now(timezone.utc)
    buduce = [g for g in utakmice if not g["played"] and datetime.fromisoformat(g["utc"].replace("Z", "+00:00")) > sada]
    kola = sorted({g["round"] for g in buduce})[:broj_kola]
    dani = {}                         # lokalni datum -> vreme prve utakmice
    for g in buduce:
        if g["round"] not in kola:
            continue
        t = datetime.fromisoformat(g["utc"].replace("Z", "+00:00")).astimezone().replace(tzinfo=None)
        dani[t.date()] = min(dani.get(t.date(), t), t)
    termini = []
    for dan, prva in sorted(dani.items()):
        t = datetime(dan.year, dan.month, dan.day, PRVI_SAT)
        while t < prva:
            if t > datetime.now():
                termini.append(t.strftime("%Y-%m-%dT%H:%M"))
            t += timedelta(hours=1)
    plan = {"napravljeno": datetime.now().strftime("%Y-%m-%dT%H:%M"), "kola": kola,
            "dani": {d.isoformat(): p.strftime("%H:%M") for d, p in sorted(dani.items())}, "termini": termini}
    with open(RASPORED, "w", encoding="utf-8") as f:
        json.dump(plan, f, ensure_ascii=False, indent=1)
    return plan


def ucitaj_plan():
    if not os.path.exists(RASPORED):
        return None
    with open(RASPORED, encoding="utf-8") as f:
        return json.load(f)


def termini_plana():
    plan = ucitaj_plan()
    return [datetime.fromisoformat(t) for t in (plan or {}).get("termini", [])]


def u_terminu(sada=None):
    """Da li je sada planirani termin (ili do TOLERANCIJA_MIN posle njega, ako je Mac spavao)."""
    sada = sada or datetime.now()
    return any(t <= sada <= t + timedelta(minutes=TOLERANCIJA_MIN) for t in termini_plana())


def zakazi_budjenja():
    """Zakaže buđenje za svaki budući termin iz plana (preskače postojeća). Traži sudo dozvolu iz instaliraj.sh."""
    postojeca = sh([PMSET, "-g", "sched"], proveri=False).stdout
    nova, greska = 0, None
    sada = datetime.now()
    for t in termini_plana():
        b = t + timedelta(seconds=BUDJENJE_POSLE_SEK)
        if b <= sada + timedelta(minutes=1):
            continue
        if b.strftime("%m/%d/%Y %H:%M:%S") in postojeca:
            continue
        r = sh(["/usr/bin/sudo", "-n", PMSET, "schedule", "wake", b.strftime("%m/%d/%y %H:%M:%S")], proveri=False)
        if r.returncode != 0:
            greska = (r.stderr or r.stdout).strip()
            break
        nova += 1
    if greska:
        log(f"⚠️  buđenje nije zakazano ({greska}). Pokreni jednom: sudo sh auto/instaliraj.sh")
    else:
        ostalo = sum(1 for t in termini_plana() if t > sada)
        log(f"buđenja: {nova} novih zakazano; ukupno {ostalo} budućih termina u planu")
        if ostalo == 0:
            log("⚠️  plan je potrošen - napravi novi: sudo sh auto/instaliraj.sh")


def plist():
    # launchd nema godinu u terminu, zato skripta sa --zakazano sama proveri da je termin iz plana
    termini = "".join(f"""
    <dict><key>Month</key><integer>{t.month}</integer><key>Day</key><integer>{t.day}</integer><key>Hour</key><integer>{t.hour}</integer><key>Minute</key><integer>{t.minute}</integer></dict>"""
                      for t in termini_plana())
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>rs.kladza.auto</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-is</string>
    <string>{PYTHON}</string><string>{os.path.abspath(__file__)}</string><string>--zakazano</string>
  </array>
  <key>WorkingDirectory</key><string>{KLADZA}</string>
  <!-- bez ovoga macOS "prigušuje" pozadinske zadatke: pauze između zahteva se razvuku ~8x -->
  <key>ProcessType</key><string>Interactive</string>
  <key>LowPriorityIO</key><false/>
  <key>StartCalendarInterval</key>
  <array>{termini}
  </array>
  <key>StandardOutPath</key><string>{os.path.join(AUTO, "launchd.log")}</string>
  <key>StandardErrorPath</key><string>{os.path.join(AUTO, "launchd.log")}</string>
</dict>
</plist>
"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--proba", action="store_true", help="bez git-a")
    ap.add_argument("--plist", action="store_true", help="ispiši launchd plist (koristi instaliraj.sh)")
    ap.add_argument("--zakazi", action="store_true", help="samo zakaži buđenja")
    ap.add_argument("--planiraj", action="store_true", help="napravi raspored termina iz rasporeda EuroLeague")
    ap.add_argument("--zakazano", action="store_true", help="(launchd) radi samo ako je sada termin iz plana")
    a = ap.parse_args()
    if a.planiraj:
        plan = planiraj()
        print(f"Kola {plan['kola']}, {len(plan['termini'])} termina:")
        po_danu = {}
        for t in plan["termini"]:
            po_danu.setdefault(t[:10], []).append(t[11:16])
        for d, prva in plan["dani"].items():
            sati = po_danu.get(d, [])
            print(f"  {datetime.fromisoformat(d):%a %d.%m.}  prva utakmica {prva}  ->  "
                  + (f"{sati[0]}-{sati[-1]} ({len(sati)} pokretanja)" if sati else "nema (prošlo)"))
        return 0
    if a.zakazano and not u_terminu():
        return 0                      # launchd okinuo van plana (npr. isti datum sledeće godine)
    if a.plist:
        print(plist(), end="")
        return 0
    if a.zakazi:
        zakazi_budjenja()
        return 0
    skrati_dnevnik()
    log("──── pokretanje" + (" (proba, bez git-a)" if a.proba else ""))
    t0 = time.time()
    try:
        if not cekaj_mrezu():
            log("❌ nema mreže ni posle 2 min, odustajem")
            return 1
        r = subprocess.run([PYTHON, "glavni.py"], cwd=KLADZA, capture_output=True, text=True, timeout=1500)
        for red in (r.stdout + r.stderr).splitlines():
            if any(x in red for x in ("✅", "❌", "⚠️", "kvota", "preporuka", "do sada", "arhiva", "Error", "Traceback")):
                log("   " + red.strip())
        if r.returncode != 0:
            log(f"❌ glavni.py nije uspeo (kod {r.returncode})")
            return 1
        if not a.proba:
            posalji_stranicu()
            log(f"stranica poslata na granu '{GRANA_STRANICE}' (GitHub je objavljuje za ~30 s)")
            try:
                log("podaci/: " + posalji_podatke())
            except Exception as e:     # stranica je važnija; podaci će otići sledeći put
                log(f"⚠️  podaci/ nisu poslati: {e}")
        return 0
    except Exception as e:
        log(f"❌ {e}")
        return 1
    finally:
        zakazi_budjenja()
        log(f"kraj za {time.time() - t0:.0f}s")


if __name__ == "__main__":
    sys.exit(main())
