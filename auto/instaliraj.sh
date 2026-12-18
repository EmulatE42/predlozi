#!/bin/sh
# Jednokratna instalacija automatskog pokretanja. Pokreni iz foldera kladza:
#     sudo sh auto/instaliraj.sh
# Radi tri stvari:
#   1. dozvola da skripta bez lozinke zakazuje buđenje Mac-a (samo komanda "pmset schedule wake")
#   2. launchd zadatak rs.kladza.auto koji pokreće auto/automatski.py u terminima iz TERMINI
#   3. zakazuje prva buđenja
set -e
if [ "$(id -u)" != "0" ] || [ -z "$SUDO_USER" ]; then
  echo "Pokreni sa sudo:  sudo sh auto/instaliraj.sh"; exit 1
fi
KORISNIK="$SUDO_USER"
UID_K=$(id -u "$KORISNIK")
DIR="$(cd "$(dirname "$0")/.." && pwd)"
PY="$DIR/.venv/bin/python"
PLIST="/Users/$KORISNIK/Library/LaunchAgents/rs.kladza.auto.plist"

# 1) sudo dozvola samo za zakazivanje buđenja
TMP=$(mktemp)
echo "$KORISNIK ALL=(root) NOPASSWD: /usr/bin/pmset schedule wake *" > "$TMP"
visudo -cf "$TMP" >/dev/null
install -m 440 -o root -g wheel "$TMP" /etc/sudoers.d/kladza-pmset
rm -f "$TMP"
echo "✅ dozvola za buđenje: /etc/sudoers.d/kladza-pmset"

# 2) launchd zadatak (kao korisnik, ne root)
sudo -u "$KORISNIK" mkdir -p "/Users/$KORISNIK/Library/LaunchAgents"
sudo -u "$KORISNIK" "$PY" "$DIR/auto/automatski.py" --plist > "$PLIST"
chown "$KORISNIK" "$PLIST"
launchctl bootout "gui/$UID_K/rs.kladza.auto" 2>/dev/null || true
launchctl bootstrap "gui/$UID_K" "$PLIST"
echo "✅ zadatak: $PLIST"

# 3) prva buđenja
sudo -u "$KORISNIK" "$PY" "$DIR/auto/automatski.py" --zakazi
pmset -g sched | grep -i "wake at" | grep "pmset" || true
echo "Gotovo. Dnevnik: $DIR/auto/dnevnik.log"
