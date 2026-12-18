"""
Prikupljanje kvota sa svih kladionica paralelno.
Ako jedna kladionica ne radi, ostale rade normalno - greška se samo upiše u status.
"""
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

import podesavanja as P

from .balkanbet import balkanbet
from .meridian import meridian
from .merkur_soccer import merkur, soccer
from .mozzart import mozzart

SVE = {
    "merkur": merkur,
    "soccer": soccer,
    "balkanbet": balkanbet,
    "mozzart": mozzart,
    "meridian": meridian,
}

NAZIVI = {
    "merkur": "Merkur",
    "soccer": "Soccer",
    "balkanbet": "Balkan Bet",
    "mozzart": "Mozzart",
    "meridian": "Meridian",
}


def prikupi_sve(log=print):
    """Vraća (ponude, status) gde je status: kladionica -> {ok, broj, poruka, sekundi}."""
    aktivne = [k for k, uklj in P.KLADIONICE.items() if uklj and k in SVE]
    ponude, status = [], {}

    def jedna(k):
        t0 = time.time()
        poruke = []
        try:
            rez = SVE[k](log=lambda m: poruke.append(m.strip()))
            return k, rez, {"ok": True, "broj": len(rez), "poruka": "; ".join(poruke), "sekundi": round(time.time() - t0, 1)}
        except Exception as e:  # noqa
            traceback.print_exc()
            return k, [], {"ok": False, "broj": 0, "poruka": f"{type(e).__name__}: {e}"[:300],
                           "sekundi": round(time.time() - t0, 1)}

    with ThreadPoolExecutor(max_workers=len(aktivne) or 1) as ex:
        for k, rez, st in ex.map(jedna, aktivne):
            ponude.extend(rez)
            status[k] = st
            znak = "✅" if st["ok"] else "❌"
            dod = f" - {st['poruka']}" if st["poruka"] else ""
            log(f"   {znak} {NAZIVI[k]}: {st['broj']} kvota ({st['sekundi']}s){dod}")
    return ponude, status
