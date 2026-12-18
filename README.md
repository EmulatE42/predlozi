# Evroliga: igrači više/manje

Stranica sa predlozima za klađenje na igrače Evrolige (poeni, skokovi, asistencije, trojke, P+S+A…).
Kvote se skupljaju sa **Merkura, Soccera, Balkan Beta, Mozzarta i Meridiana**. Model ih poredi sa
minutima i učinkom igrača (forma, sezona, prošla sezona), protivnikom (tempo, odbrana, DvP po poziciji),
rasporedom (odmor, putovanje), domaćim terenom i saigračima van sastava.

## Kako radi

```
otvoriš stranicu ──► prikaže poslednje kvote + vreme prikupljanja
        │
        └─ ako su starije od 15 min ──► Cloudflare Worker ──► GitHub Actions (osvezi.yml)
                                                                 │  python glavni.py
                                                                 │  (kvote, model, data.json)
           stranica na 15 s proverava data.json ◄── objava na GitHub Pages
           i sama se osveži kad stignu nove kvote (~2-3 min)
```

`glavni.py` radi sledeće:
1. **EuroLeague**: raspored i box score svake odigrane utakmice (keš u `podaci/box/`).
2. **Povrede**: EuroLeague Fantasy (`is_injured`, šansa da igra). Opciono, traži `FANTASY_TOKEN`.
3. **Kvote**: svih 5 kladionica paralelno. Ako jedna padne, ostale rade normalno.
4. **Uparivanje** imena ("A.Simons", "Tanaskovic, Nikola" → EuroLeague igrač). Igrač se traži samo u te dve ekipe.
5. **Model i preporuke**, pa **praćenje**: pamti se ono što je predlog u poslednjem pokretanju pre početka utakmice (predlog koji nestane pre utakmice se briše), a posle utakmice se proverava ishod.
6. `_site/`: statična stranica + `data.json`.

## Lokalno pokretanje

```bash
cd kladza
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python glavni.py --otvori          # prikupi sve i otvori stranicu u browseru
.venv/bin/python glavni.py --samo meridian   # samo neke kladionice
.venv/bin/python test_modela.py              # test modela na prošlim kolima
```

Prvo pokretanje skida sve box score-ove sezone (~5 min), posle toga traje par sekundi.

## Tiket

Dugme **+** u Predlozima (ili VIŠE/MANJE u detaljima bilo koje linije) dodaje par na tiket. Tab **Tiket**
računa ukupnu kvotu, šansu prolaza i EV za izabranu kladionicu i poredi isti tiket po kladionicama.
Upozorava na isti meč ili igrača, stare kvote, utakmice koje su počele i promenjene kvote.
Tiket se čuva u browseru (localStorage).

## Model (`model.py`, sve konstante u `podesavanja.py`)

```
očekivanje = očekivani minuti × učinak po minutu × kontekst (tempo, protivnik/DvP, dom, odmor, saigrači)
```

**1. Minuti**
- proseci poslednjih 3/5/10 utakmica i sezone (`MINUTI_TEZINE`)
- uloga starter/klupa po poslednjim utakmicama (`UDEO_ULOGE`)
- utakmice sa 5 ličnih manje se računaju (`FAUL_TEZINA`)
- očekivana razlika iz jačine timova: u ubedljivim mečevima starteri igraju manje (`UTICAJ_RAZLIKE`)
- dva meča u nedelji i putovanje od prethodne dvorane (`UTICAJ_ODMORA`)
- novi igrač na istoj poziciji (`UTICAJ_NOVOG_IGRACA`, isključeno jer test ne pokazuje korist)
- rasipanje minuta ulazi u širinu raspodele (`UTICAJ_RASIPANJA_MINUTA`)

**2. Učinak po minutu**
- poslednjih 5 i 10 utakmica, sezona, a prošla sezona (`PROSLA_SEZONA`) kao početna procena
- poeni i trojke iz šuteva za 2/3 i slobodnih bacanja po minutu × procenat vraćen ka proseku pozicije (`UDEO_SUTA`)

**3. Protivnik**
- tempo: broj poseda obe ekipe (`UTICAJ_TEMPA`)
- koliko igrači postižu protiv tog tima u odnosu na svoj uobičajen učinak (za poene to je odbrambeni
  rejting), cela sezona + poslednjih 5 utakmica, i dorada po poziciji, DvP (`UTICAJ_PROTIVNIKA`, `K_DVP_UTAKMICA`)
- skokovi: koliko protivnik promašuje i koliko skuplja u napadu/odbrani (`SKOKOVI_STRUKTURNO`)
- igrač koji fali protivniku (`UTICAJ_ODSUTNIH_PROTIVNIKA`, isključeno jer test ne pokazuje korist)

**4. Kontekst tima**
- saigrači van sastava (povređeni ili upitni po Dunkestu, oni koji su propustili poslednje 3 utakmice i oni koji
  su otišli iz tima): njihovi minuti idu igračima iste pozicije, a šutevi, asistencije i skokovi ostalima, po udelu
  (`UTICAJ_ODSUTNIH_MIN`, `UTICAJ_ODSUTNIH`)
- domaći teren (`UTICAJ_DOMACINA`)
- pozicije igrača dolaze iz EuroLeague API-ja (`podaci/pozicije.json`), dvorane iz rasporeda

**Raspodela i tržište**
- negativna binomna (PIR: normalna); varijansa = rasipanje pri datim minutima + rasipanje minuta (`SIRINA_RASPODELE`)
- **tržište**: iz dvostranih kvota (bez marže) računa se očekivanje koje „tržište veruje”. Njime se
  procenjuju i alternativne linije i stepenice (15+, 20+…)
- **konačno** = `TEZINA_MODELA` × model + ostatak × tržište; preporuka ako je EV ≥ `MIN_EV`
- u detaljima linije na stranici piše šta je model uzeo u obzir (minuti, ko fali, odmor, korekcije)

### Test i podešavanje

```bash
.venv/bin/python test_modela.py              # izveštaj: log-skor, pristrasnost, MAE, kalibracija
.venv/bin/python test_modela.py --ablacija   # koliko svaki deo modela pomaže (isključuje jedan po jedan)
.venv/bin/python test_modela.py --podesi     # predlaže bolje vrednosti parametara (podesi na pola kola, proveri na drugoj polovini)
```
Glavna mera je **log-skor** (manji je bolji): kažnjava i promašeno očekivanje i pogrešnu širinu raspodele.
Pristrasnost treba da bude oko 0, a kalibracija oko 0.20 u svakoj od 5 grupa.
Napomena: u testu se zna ko je stvarno izostao, a u pravom radu to dolazi iz liste povreda.

### Prilagođavanje na stvarnim kvotama (arhiva)

Svako pokretanje pre utakmice upisuje u `podaci/arhiva_E2026.json` sve **glavne granice** (i svaku koja je bila predlog):
prvi i poslednji snimak pre početka (kvote, verovatnoća modela, tržišta i konačna, EV), a posle utakmice ostvareni učinak.
Što se češće pokreće pred utakmice, to su „poslednje” kvote bliže zatvaranju.

```bash
.venv/bin/python test_modela.py --kvote      # TEZINA_MODELA (log-loss) i MIN_EV (simulirani ROI) na arhivi
```
Ništa ne menja, samo ispisuje; upozorava kad je uzorak mali (ispod ~300 granica). Log-loss je pouzdaniji od ROI-a
dok se ne skupi bar nekoliko stotina opklada. Odluku o promeni upiši ručno u `podesavanja.py`.

Tab **Rezultati** prikazuje: profit kroz vreme, podelu po statistici i strani, kalibraciju (predlozi i sve glavne
granice iz arhive) i **kretanje kvote** (CLV): kvota kad se predlog prvi put pojavio naspram kvote na istoj granici
pred početak. Uračunati su i predlozi koji su kasnije nestali.

## Postavljanje na GitHub Pages

1. Napravi novi repo (npr. `kladza`) i stavi sadržaj ovog foldera u njegov koren.
2. Repo → **Settings → Pages → Source: GitHub Actions**.
3. (opciono) **Settings → Secrets → Actions → `FANTASY_TOKEN`**: isti token kao za fantasy tabele (za povrede).
4. **Actions → Osveži kvote → Run workflow**: prvo pokretanje pravi stranicu.

Workflow se pokreće i sam na svaka 2 sata (8-22h UTC), da praćenje predloga radi i bez otvaranja stranice.

### Dugme „Osveži kvote” (Cloudflare Worker)

Stranica ne sme da sadrži GitHub token, pa ga čuva mali besplatni Worker:

1. Na GitHub-u: **Settings → Developer settings → Fine-grained tokens → Generate**.
   Repo access: *samo ovaj repo*; Permissions: **Actions: Read and write**.
2. Na [dash.cloudflare.com](https://dash.cloudflare.com): **Workers & Pages → Create → Worker**, nalepi `worker/worker.js`, Deploy.
3. Worker → **Settings → Variables and Secrets**:
   `GITHUB_TOKEN` (Secret), `REPO` = `korisnik/kladza`, `WORKFLOW` = `osvezi.yml`, `BRANCH` = `main`,
   `ALLOWED_ORIGIN` = `https://korisnik.github.io`, `COOLDOWN_SEC` = `180`.
4. U `web/config.js` upiši `WORKER_URL` (npr. `https://kladza.tvoje-ime.workers.dev`) i pushuj.

## Poznata ograničenja (v1)

- **GitHub Actions radi sa američkih servera.** Neka kladionica može da blokira takav saobraćaj
  (na stranici će njen čip biti crven). Rešenje: workflow na tvom Mac-u (self-hosted runner).
- **Kvote za igrače se pojavljuju kasno**, obično na dan utakmice. Kad ih nema, tab *Projekcije* daje fer linije modela.
- **Soccer**: parser je napisan po Merkurovom formatu (ista platforma), ali još nije proveren na pravoj
  EL ponudi. Proveri čip „Soccer” kad postave kvote za igrače.
- Model zna za povrede saigrača samo iz Dunkest liste (treba `FANTASY_TOKEN`) i iz propuštenih utakmica.
  Ne zna za odluke trenera u poslednjem trenutku, pa velika razlika „model / tržište” često znači da tržište zna nešto što model ne zna.
- Prvo pokretanje skida i prošlu sezonu (~400 box score-ova, desetak minuta). Keš je u `podaci/box_E2025/`.
- Uparivanje imena: ako se neko ime ne upari, piše na dnu stranice. Ručna ispravka ide u
  `podaci/rucna_imena.json`: `{"ime kod kladionice malim slovima": "šifra EL igrača"}`.

## Struktura

| fajl | šta radi |
|---|---|
| `glavni.py` | pokreće sve korake i pravi `_site/` |
| `podesavanja.py` | sve konstante modela i preporuka |
| `euroleague.py` | raspored, box score-ovi (keš, tekuća i prošla sezona), pozicije igrača |
| `povrede.py` | povrede iz EuroLeague Fantasy |
| `kladionice/` | po jedan modul za svaku kladionicu + zajednički delovi |
| `uparivanje.py` | ime kod kladionice → EuroLeague igrač i utakmica |
| `model.py` | projekcije i verovatnoće |
| `analiza.py` | spaja kvote, model i tržište u redove i preporuke |
| `pracenje.py` | istorija predloga i ishodi |
| `arhiva.py` | arhiva svih glavnih granica sa ishodom, kalibracija i kretanje kvote (CLV) |
| `test_modela.py` | test modela na prošlim kolima, ablacija i podešavanje parametara |
| `web/` | stranica (HTML/CSS/JS), `config.js` za URL Worker-a |
| `worker/worker.js` | Cloudflare Worker za dugme „Osveži” |
