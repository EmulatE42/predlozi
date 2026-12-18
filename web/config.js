// Podešavanja stranice.
window.KLADZA_CONFIG = {
  // URL Cloudflare Worker-a koji pokreće GitHub Actions (vidi README, korak 3).
  // Prazno = nema dugmeta "Osveži kvote" ni automatskog osvežavanja.
  WORKER_URL: "",
  // Ako su kvote starije od ovoliko minuta kad se stranica otvori, osveži ih automatski.
  AUTO_OSVEZI_MINUTA: 15,
  // Koliko često proveravati da li su stigle nove kvote, i koliko najduže čekati.
  PROVERA_SEKUNDI: 15,
  MAX_CEKANJE_MINUTA: 8,
};
