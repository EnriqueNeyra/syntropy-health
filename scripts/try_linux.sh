#!/bin/sh
# Tries a build on a throwaway Linux machine with systemd, the way somebody with a home server uses it. For what the CI's
# Ubuntu can't show: other distributions, an update from an older release with records in it, and a real restart.
# It ends by deleting the records, so it stops where it didn't make them itself. As root, each FOLDER holding a wheel,
# its install.sh and its list of dependencies (requirements.txt, or a release's Syntropy-Health-requirements.txt):
#
#   sh try_linux.sh before FOLDER    install the older release, and set it up with the made-up sample person
#   sh try_linux.sh after FOLDER     update it to the build, and go through what people do
#   sh try_linux.sh restarted        after restarting the machine
#   sh try_linux.sh remove FOLDER    uninstall, which keeps the records, then again with --purge, which doesn't
set -u

DATA=/var/lib/syntropy-health
MINE=/root/.syntropy-try          # made by "before": this machine is one of these, and what it held
URL=http://localhost:8000
PASSWORD='correct horse battery'
FAILED=0
export PATH="/usr/local/bin:$PATH"

good() { printf '  ok   %s\n' "$*"; }
bad() { printf '  BAD  %s\n' "$*"; FAILED=1; }
check() { what="$1"; shift; if "$@" >/tmp/try.out 2>&1; then good "$what"; else bad "$what"; tail -n 6 /tmp/try.out | sed 's/^/         /'; fi; }
finish() { [ "$FAILED" = 0 ] && echo "All good." || echo "Something needs a look."; exit "$FAILED"; }

[ "$(id -u)" = 0 ] || { echo "Run this as root." >&2; exit 2; }
[ "${1:-}" = before ] || [ -f "$MINE/marker" ] || { echo "Run \"before\" first: this only touches what it installed itself." >&2; exit 2; }

package() {
  wheel="$(find "$1" -maxdepth 1 -name '*.whl' | head -n 1)"
  list="$1/requirements.txt"; [ -f "$list" ] || list="$1/Syntropy-Health-requirements.txt"
  [ -f "$wheel" ] && [ -f "$list" ] && [ -f "$1/install.sh" ] || { echo "$1 needs a wheel, install.sh and a list of dependencies" >&2; exit 2; }
}

install_it() {
  package "$1"
  started="$(date +%s)"
  if sh "$1/install.sh" --source "$wheel" --constraints "$list" >/tmp/try.install 2>&1; then good "install.sh, in $(($(date +%s) - started)) s"
  else bad "install.sh"; tail -n 20 /tmp/try.install; exit 1; fi
  grep -i "couldn't\|warning\|error" /tmp/try.install | sed 's/^/         /'
}

answers() { i=0; until curl -fs "$URL/health" >/tmp/try.health 2>/dev/null; do i=$((i + 1)); [ "$i" -lt 120 ] || return 1; sleep 0.5; done; }
ask() { path="$1"; shift; curl -fsS -b "$MINE/cookies" -c "$MINE/cookies" -H 'X-Requested-With: syntropy' -H 'Content-Type: application/json' "$URL$path" "$@"; }
# What the sample person's records come to, to compare before and after. Counts, since dates move on by themselves.
held() { ask /api/profiles | tr ',{' '[\n*]' | grep -c '"name"'; ask "/api/categories?profile_id=$(cat "$MINE/sample")" | tr -d ' \n'; echo; }
nobody_can() { ! su -s /bin/sh nobody -c "$1" >/tmp/try.out 2>&1; }

running() {
  check "the service runs" systemctl is-active syntropy-health
  check "the server answers" answers
  check "it starts with the computer" systemctl is-enabled syntropy-health
  check "the daily check for updates is on" systemctl is-enabled syntropy-health-update.timer
  home="$(hostname -I | awk '{print $1}')"
  check "the door for other devices answers on $home" sh -c "curl -sk --max-time 5 https://$home:8443/ | grep -i pair"
  check "nothing in $DATA belongs to root" sh -c "! find $DATA -user root | grep ."
  if journalctl -u syntropy-health -b --no-pager | grep -E 'Traceback|ERROR|CRITICAL' >/tmp/try.log; then bad "the log is clean"; head -n 5 /tmp/try.log; else good "the log is clean"; fi
  if command -v ausearch >/dev/null 2>&1 && ausearch -m avc -ts boot 2>/dev/null | grep -i syntropy >/tmp/try.avc; then bad "SELinux refused something"; head -n 5 /tmp/try.avc; fi
}

case "${1:-}" in
before)
  [ ! -e "$DATA" ] || [ -f "$MINE/marker" ] || { echo "$DATA is already here. This is only for a machine that can lose its records." >&2; exit 2; }
  mkdir -p "$MINE"; chmod 700 "$MINE"; : > "$MINE/marker"
  install_it "$2"
  check "the server answers" answers
  check "setup" ask /api/setup -d "{\"password\":\"$PASSWORD\",\"profile_name\":\"Zoë Größe\",\"accept_terms\":true,\"timezone\":\"Europe/Berlin\"}"
  check "the end of setup" ask /api/onboarding/done -X POST -d '{}'
  ask /api/profiles/sample -X POST -d '{}' 2>/dev/null | tr ',{' '[\n*]' | sed -n 's/^"id":"\(prf_[^"]*\)".*/\1/p' | head -n 1 > "$MINE/sample"
  held > "$MINE/held"
  if [ -s "$MINE/sample" ] && grep -q '[1-9]' "$MINE/held"; then good "the sample person"; else bad "the sample person"; fi
  finish;;
after)
  install_it "$2"
  package "$2"; new="$(basename "$wheel" | cut -d- -f2)"
  answers; check "it's $new now" grep "\"version\":\"$new\"" /tmp/try.health
  running
  held > "$MINE/now"; check "the same people and records" cmp "$MINE/held" "$MINE/now"
  echo "As somebody who isn't root:"
  for command in accounts "key status" pair "backup /tmp"; do
    if nobody_can "syntropy-health $command" && grep -q "sudo syntropy-health $command" /tmp/try.out && ! grep -q Traceback /tmp/try.out; then good "$command says to use sudo"
    else bad "$command says to use sudo"; tail -n 3 /tmp/try.out; fi
  done
  check "version" su -s /bin/sh nobody -c "syntropy-health version"
  check "info" su -s /bin/sh nobody -c "syntropy-health info | grep 'https://.*:8443'"
  check "service status" su -s /bin/sh nobody -c "syntropy-health service status"
  echo "As root:"
  check "info names an address for other devices" sh -c "syntropy-health info | grep 'https://.*:8443'"
  check "accounts" sh -c "syntropy-health accounts | grep Zoë"
  check "pair gives a code" sh -c "syntropy-health pair | grep -E '[A-Z0-9]{4}-[A-Z0-9]{4}'"
  check "key status" syntropy-health key status
  rm -rf "$MINE/copies"; mkdir -p "$MINE/copies"; printf 'a passphrase to try' > "$MINE/passphrase"
  check "an encrypted backup" syntropy-health backup "$MINE/copies" --passphrase-file "$MINE/passphrase"
  copy="$(find "$MINE/copies" -name '*.syntropy' | head -n 1)"
  check "checking it" syntropy-health restore "$copy" --check --passphrase-file "$MINE/passphrase"
  ask "/api/profiles/$(cat "$MINE/sample")" -X DELETE >/dev/null 2>&1
  systemctl stop syntropy-health
  check "restoring it" syntropy-health restore "$copy" --passphrase-file "$MINE/passphrase" --yes
  systemctl start syntropy-health; answers
  ask /api/auth/login -d "{\"password\":\"$PASSWORD\"}" >/dev/null 2>&1
  held > "$MINE/now"; check "the sample person is back" cmp "$MINE/held" "$MINE/now"
  check "running the installer again" sh "$2/install.sh" --source "$wheel" --constraints "$list" --no-ocr
  running
  if command -v tesseract >/dev/null 2>&1; then good "Tesseract is there for photos"; else bad "Tesseract is there for photos"; fi
  finish;;
restarted)
  running
  ask /api/auth/login -d "{\"password\":\"$PASSWORD\"}" >/dev/null
  held > "$MINE/now"; check "the same people and records" cmp "$MINE/held" "$MINE/now"
  finish;;
remove)
  script="$(find "${2:-/nowhere}" -maxdepth 1 -name install.sh 2>/dev/null)"; [ -n "$script" ] || { echo "remove needs the FOLDER with install.sh" >&2; exit 2; }
  check "uninstalling" sh "$script" --uninstall
  check "the records are still there" test -f "$DATA/syntropy.db"
  check "nothing is left running" sh -c "! pgrep -u syntropy"
  check "uninstalling with --purge" sh "$script" --uninstall --purge
  check "nothing is left" sh -c "! ls -d $DATA /etc/syntropy-health /opt/syntropy-health /usr/local/bin/syntropy-health /etc/systemd/system/syntropy-health* 2>/dev/null | grep . && ! id syntropy"
  rm -rf "$MINE"
  finish;;
*) sed -n '2,12p' "$0"; exit 2;;
esac
