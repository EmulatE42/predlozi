"""
Sva podešavanja na jednom mestu - ovde se "igramo" sa modelom.
"""

# ------------------------------------------------------------------
# Sezona
# ------------------------------------------------------------------
SEZONA = "E2026"            # EuroLeague 2026-27
TAKMICENJE = "E"
PROSLA_SEZONA = "E2025"     # koristi se kao početna procena učinka igrača ("" = isključi)

# ------------------------------------------------------------------
# Koje kladionice se čitaju (isključi neku stavljanjem False)
# ------------------------------------------------------------------
KLADIONICE = {
    "merkur": True,
    "soccer": True,
    "balkanbet": True,
    "mozzart": True,
    "meridian": True,
}

# ------------------------------------------------------------------
# Model
# ------------------------------------------------------------------
MIN_UTAKMICA = 4            # igrač sa manje odigranih utakmica ne dobija preporuku
MIN_MINUTA_ZA_UTAKMICU = 3  # utakmice sa manje minuta se ne računaju

# Vrednosti su podešene testom na prošlim kolima (python test_modela.py --podesi / --ablacija).
# Komentar "test:" kaže koliko je taj deo pomogao kad je dodat (log-skor, manje = bolje).

# --- 1. Minuti
MINUTI_TEZINE = {"3": 0.0, "5": 0.2, "10": 0.3, "sezona": 0.5}   # proseci poslednjih 3/5/10 i sezone
#   test: poslednje 3 utakmice ne pomažu (previše šuma), zato imaju težinu 0
UDEO_ULOGE = 0.75           # minuti po ulozi (starter / klupa) iz poslednjih utakmica; test: malo pomaže
FAUL_TEZINA = 0.5           # težina utakmice u kojoj je igrač izbačen sa 5 ličnih (1 = kao ostale); test: malo pomaže
UTICAJ_RAZLIKE = 0.5        # očekivana razlika: starteri igraju manje u ubedljivim mečevima (0 = isključi)
#   test: efekat postoji u podacima (~0.15 min manje po poenu razlike za startere), ali ne poboljšava prognozu merljivo
UTICAJ_ODMORA = 0.5         # dva meča u nedelji / dugo putovanje (0 = isključi); test: bez merljivog efekta
DUPLA_DANA = 2              # utakmica posle <= ovoliko dana odmora = "dva meča u nedelji"
PUT_DALEKO_KM = 1500        # putovanje od prethodne utakmice preko ovoga = "daleko"
K_UMOR_UTAKMICA = 40        # skupljanje efekta odmora/putovanja ka nuli (broj utakmica tima)
UTICAJ_NOVOG_IGRACA = 0.0   # novi saigrač iste pozicije -> veća težina utakmica od njegovog dolaska
#   test: odmaže (malo), zato je isključeno; uključi sa 1.0
NOVI_IGRAC_UTAKMICA = 3     # novi saigrač = prvi nastup u poslednjih N utakmica tima
NOVI_IGRAC_K = 2            # koliko brzo se prelazi na minute od njegovog dolaska
MAX_MINUTA = 38
UTICAJ_RASIPANJA_MINUTA = 1.5   # koliko rasipanje minuta širi raspodelu; test: NAJVEĆI dobitak od svih delova

# --- 2. Učinak po minutu
UCINAK_TEZINE = {"5": 0.2, "10": 0.2, "sezona": 0.6}   # poslednjih 5 / 10 / sezona (+ prošla sezona); test: pomaže
K_FORMA_MINUTA = 60         # prozori 5/10 se skupljaju ka sezoni kao da imaju još ovoliko minuta
PRIOR_PROSLA_MINUTA = 300   # najviše ovoliko "minuta" prošle sezone ulazi u procenu; test: pomaže
PRIOR_LIGA_MINUTA = 80      # bez prošle sezone: prosek pozicije sa ovoliko minuta
UDEO_SUTA = 1.0             # poeni/trojke: 1 = iz šuteva po minutu × procenat, 0 = direktno iz poena; test: pomaže
K_PROCENAT = {"2": 60, "3": 120, "FT": 40}   # procenti šuta se skupljaju ka proseku pozicije (broj šuteva)

# --- 3. Protivnik
UTICAJ_TEMPA = 0.5          # broj poseda obe ekipe (0 = isključi); test: bez merljivog efekta
UTICAJ_PROTIVNIKA = 0.5     # 0 = ignoriši protivnika, 1 = puna korekcija (odbrana + DvP po poziciji); test: pomaže
K_PROTIVNIK_UTAKMICA = 6    # skupljanje faktora protivnika ka 1 (broj utakmica)
K_DVP_UTAKMICA = 10         # skupljanje DvP (po poziciji) ka faktoru celog tima; test: vrlo malo pomaže
UDEO_SKORE_FORME_PROTIVNIKA = 0.3   # težina poslednjih 5 utakmica protivnika
SKOKOVI_STRUKTURNO = True   # skokovi iz promašaja protivnika i njihovog skoka u napadu/odbrani; test: vrlo malo pomaže
UTICAJ_ODSUTNIH_PROTIVNIKA = 0.0   # igrač koji fali protivniku (npr. centar -> više skokova)
K_SA_BEZ_PROTIVNIK = 1e9    # 1e9 = ne koristi stvarne utakmice protivnika "bez igrača X"
#   test: oba dela odmažu (premalo utakmica), zato su isključena

# --- 4. Kontekst tima
UTICAJ_DOMACINA = 1.0       # 0 = ignoriši domaći teren, 1 = puna korekcija iz lige
ROTACIJA_MIN_MINUTA = 12    # saigrač se računa kao bitan ako prosečno igra bar ovoliko
UTICAJ_ODSUTNIH = 0.25      # deo učinka (šutevi, asistencije, skokovi) saigrača koji fali, a preuzimaju ostali
UTICAJ_ODSUTNIH_MIN = 0.3   # deo minuta saigrača koji fali, a preuzimaju igrači iste pozicije
#   test: saigrači van sastava su drugi najveći dobitak
K_SA_BEZ = 1e9              # 1e9 = ne koristi stvarne utakmice "igrač bez saigrača X", samo procenu iz udela
#   test: stvarno "sa/bez" na ovako malo utakmica ODMAŽE (šum i promene uloge tokom sezone)

# --- Raspodela
SKUPLJANJE_DISPERZIJE = 16  # koliko "lažnih" utakmica lige se meša u rasipanje igrača
SIRINA_RASPODELE = 1.4      # >1 = model je manje siguran (šira raspodela); podešava se testom

# ------------------------------------------------------------------
# Preporuke
# ------------------------------------------------------------------
TEZINA_MODELA = 0.4         # konačna verovatnoća = TEZINA_MODELA*model + (1-TEZINA_MODELA)*tržište; 18.12. 0.6->0.3 (model ~12% ispod tržišta), 19.12. ->0.4 (--kvote na 675 granica: najbolje 0.4-0.6)
MIN_EV = 0.04               # minimalna očekivana dobit (4%) da bi bilo preporuke
MAX_KVOTA = 4.0             # preko ove kvote nema preporuke (previše nesigurno)
MAX_NESLAGANJE = 0.25       # nema preporuke kad se očekivanje modela i tržišta razlikuje više od 25%
                            # (tržište verovatno zna nešto: uloga, povreda, novi igrač); računa se
                            # |model - tržište| / max(tržište, NESLAGANJE_MIN_OSNOVA)
NESLAGANJE_MIN_OSNOVA = 3.0 # da male statistike (trojke, blokade) ne ispadaju zbog razlike od pola koša

# ------------------------------------------------------------------
# Mreža
# ------------------------------------------------------------------
PAUZA_IZMEDJU_ZAHTEVA = 0.25   # sekundi
ISTOVREMENIH_ZAHTEVA = 4       # koliko igrača jedne kladionice se skida odjednom (Merkur, Soccer, Balkan Bet)
TIMEOUT = 30

# Statistike koje znamo da računamo (ključ -> opis)
STATISTIKE = {
    "PTS": "Poeni",
    "REB": "Skokovi",
    "AST": "Asistencije",
    "3PM": "Trojke",
    "PRA": "Poeni+Skokovi+Asistencije",
    "PR": "Poeni+Skokovi",
    "PA": "Poeni+Asistencije",
    "RA": "Skokovi+Asistencije",
    "STL": "Ukradene",
    "BLK": "Blokade",
    "TO": "Izgubljene",
    "PIR": "Indeks (PIR)",
}
