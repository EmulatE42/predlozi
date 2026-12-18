"""
Automatsko pokretanje na Mac-u (i kad je zaklopljen):
  1. sačeka mrežu (posle buđenja Wi-Fi-ju treba par sekundi)
  2. pokrene glavni.py (kvote sa tvog Mac-a -> nema Meridian 403)
  3. pošalje gotovu stranicu (_site/) na granu `stranica` -> GitHub je objavi na Pages
     (grana uvek ima samo 1 commit, pa repo ne raste)
  4. jednom dnevno sačuva podaci/ (praćenje, arhiva, keš) u granu main
  5. zakaže sledeća buđenja Mac-a (pmset), za narednih 48 h

Pokreće ga launchd (~/Library/LaunchAgents/rs.kladza.auto.plist) u terminima iz TERMINI.
Ručno:
    .venv/bin/python auto/automatski.py            # sve, kao automatski
    .venv/bin/python auto/automatski.py --proba    # bez git-a (samo glavni.py i zakazivanje buđenja)
Dnevnik: auto/dnevnik.log
"""
import argparse
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

# Lokalno vreme (Beograd). Kvote za igrače izlaze na dan utakmice, utakmice počinju 18:00-21:00,
# a jutarnje pokretanje povuče rezultate od sinoć.
TERMINI = [f"{h:02d}:00" for h in range(8, 18)]    # svaki sat 08:00-17:00
# Mac se budi 15 s POSLE termina: launchd tada vidi propušten termin i odmah pokrene skriptu.
# (Buđenje pre termina ne valja: tiho buđenje traje ~45 s, pa Mac zaspi pre nego što termin dođe.)
BUDJENJE_POSLE_SEK = 15

AUTO = os.path.dirname(os.path.abspath(__file__))
KLADZA = os.path.dirname(AUTO)
PYTHON = os.path.join(KLADZA, ".venv", "bin", "python")
SITE = os.path.join(KLADZA, "_site")
DNEVNIK = os.path.join(AUTO, "dnevnik.log")
PECAT_PODACI = os.path.join(AUTO, ".podaci_poslati")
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


def sledeci_termini(sati=48):
    sada = datetime.now()
    out = []
    for d in range(3):
        dan = (sada + timedelta(days=d)).date()
        for t in TERMINI:
            hh, mm = map(int, t.split(":"))
            b = datetime(dan.year, dan.month, dan.day, hh, mm) + timedelta(seconds=BUDJENJE_POSLE_SEK)
            if sada + timedelta(minutes=1) < b <= sada + timedelta(hours=sati):
                out.append(b)
    return out


def zakazi_budjenja():
    """Zakaže buđenja za narednih 48 h (preskače ona koja već postoje). Traži sudo dozvolu iz instaliraj.sh."""
    postojeca = sh([PMSET, "-g", "sched"], proveri=False).stdout
    nova, greska = 0, None
    for b in sledeci_termini():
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
        log(f"buđenja: {nova} novih zakazano za narednih 48 h")


def plist():
    termini = "".join(f"""
    <dict><key>Hour</key><integer>{int(t.split(':')[0])}</integer><key>Minute</key><integer>{int(t.split(':')[1])}</integer></dict>"""
                      for t in TERMINI)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key><string>rs.kladza.auto</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/caffeinate</string><string>-is</string>
    <string>{PYTHON}</string><string>{os.path.abspath(__file__)}</string>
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
    a = ap.parse_args()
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
