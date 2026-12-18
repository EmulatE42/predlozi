#!/bin/sh
# Isključi automatsko pokretanje:  sudo sh auto/ukloni.sh
set -e
KORISNIK="${SUDO_USER:-$(id -un)}"
UID_K=$(id -u "$KORISNIK")
launchctl bootout "gui/$UID_K/rs.kladza.auto" 2>/dev/null || true
rm -f "/Users/$KORISNIK/Library/LaunchAgents/rs.kladza.auto.plist"
rm -f /etc/sudoers.d/kladza-pmset
# zakazana buđenja koja je napravila skripta
pmset -g sched | sed -n "s/.*wake at \([0-9/]* [0-9:]*\) by 'pmset'.*/\1/p" | while read -r d t; do
  pmset schedule cancel wake "$(date -j -f '%m/%d/%Y %H:%M:%S' "$d $t" '+%m/%d/%y %H:%M:%S')" || true
done
echo "✅ automatsko pokretanje uklonjeno"
