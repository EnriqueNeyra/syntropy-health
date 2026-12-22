#!/usr/bin/env bash
# Runs one command of the issue automation shut away, on GitHub's Linux machines (.github/workflows/issues.yml):
#
#   sandbox.sh setup                                once per job: the user it runs as, and where Claude's servers are
#   sandbox.sh claude FOLDER SECONDS COMMAND...     can reach Claude's servers and nothing else, by address
#   sandbox.sh tests FOLDER SECONDS COMMAND...      can reach this machine only, and is given no credential
#   sandbox.sh self-check claude|tests              fails unless all of that is really so
#
# systemd does the shutting away, as it does for the service people install (app/cli.py). The command runs as a user with
# no rights, sees none of /home (the runner's own files, git's and gh's sign-ins), writes to FOLDER only, starts with an
# empty environment and an empty home folder of its own, and everything it started is gone when it ends. So a fix's tests
# can't leave anything (settings, instructions) for the model that runs after them with Claude's token.
set -euo pipefail

HOME_OF_IT=/opt/issues
# Where the Claude API answers: platform.claude.com/docs/en/api/ip-addresses, "Inbound". Not to change without notice.
CLAUDE_ADDRESSES="160.79.104.0/23 153.61.224.0/22 2607:6bc0::/48"

shut_away() {
  local kind=$1 folder=$2 seconds=$3
  shift 3
  local reach=(-p IPAddressDeny=any) given=()
  if [ "$kind" = claude ]; then
    for range in $CLAUDE_ADDRESSES; do reach+=(-p "IPAddressAllow=$range"); done
    # By name, so that the value is on no command line.
    for name in CLAUDE_CODE_OAUTH_TOKEN ANTHROPIC_API_KEY CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC; do
      [ -z "${!name:-}" ] || given+=("--setenv=$name")
    done
  else
    reach+=(-p "IPAddressAllow=127.0.0.1/32 ::1/128")      # not all of localhost: the machine's resolver is at 127.0.0.53
  fi
  local status=0 home
  home=$(sudo mktemp -d "$HOME_OF_IT/home/XXXXXXXX")
  sudo chown -hR issues:issues "$folder" "$home"
  # Without --expand-environment=no, systemd would fill in ${...} in the command itself.
  sudo --preserve-env=CLAUDE_CODE_OAUTH_TOKEN,ANTHROPIC_API_KEY,CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC \
    systemd-run --quiet --collect --wait --pipe --service-type=exec --expand-environment=no ${given[@]+"${given[@]}"} \
      --setenv=HOME="$home" --setenv=PATH=/usr/local/bin:/usr/bin:/bin --setenv=LANG=C.UTF-8 \
      -p User=issues -p Group=issues -p "WorkingDirectory=$folder" -p "RuntimeMaxSec=$seconds" "${reach[@]}" \
      -p ProtectSystem=strict -p "ReadWritePaths=$folder $home" -p ProtectHome=yes -p PrivateTmp=yes \
      -p "InaccessiblePaths=-/run/dbus -/run/systemd/resolve -/run/docker.sock -/var/run/docker.sock -/run/containerd -/run/systemd/transient" \
      -p NoNewPrivileges=yes -p CapabilityBoundingSet= -p PrivateDevices=yes -p ProtectProc=invisible \
      -p ProtectKernelTunables=yes -p ProtectKernelModules=yes -p ProtectKernelLogs=yes -p ProtectControlGroups=yes \
      -p ProtectClock=yes -p ProtectHostname=yes -p RestrictNamespaces=yes -p RestrictSUIDSGID=yes -p RestrictRealtime=yes \
      -p LockPersonality=yes -p "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK" \
      -p SystemCallFilter=@system-service -p SystemCallErrorNumber=EPERM -p TasksMax=2000 -p MemoryMax=12G \
      -- "$@" || status=$?
  sudo chown -hR "$(id -u):$(id -g)" "$folder"
  sudo rm -rf "$home"
  return "$status"
}

case "${1:-}" in
  setup)
    sudo useradd --system --shell /usr/sbin/nologin --home-dir "$HOME_OF_IT/home" issues
    sudo mkdir -p "$HOME_OF_IT/home" "$HOME_OF_IT/work"
    sudo chown "$(id -u):$(id -g)" "$HOME_OF_IT" "$HOME_OF_IT/work"
    # It can't ask for names, which would be a way to send something out, so the one it needs is written down.
    getent ahostsv4 api.anthropic.com | awk 'NR == 1 { print $1, "api.anthropic.com" }' | sudo tee -a /etc/hosts
    ;;
  claude | tests)
    shut_away "$@"
    ;;
  self-check)
    kind=${2:?claude or tests}
    folder=$(mktemp -d "$HOME_OF_IT/work/self-check.XXXX")
    # shellcheck disable=SC2016  # for the shell inside
    CLAUDE_CODE_OAUTH_TOKEN="${CLAUDE_CODE_OAUTH_TOKEN:-made-up}" shut_away "$kind" "$folder" 120 /bin/bash -c '
      bad=0
      # Each check below is that something fails, which a program that is missing would do too.
      for name in curl getent sudo touch; do command -v $name > /dev/null || { echo "::error::$name is missing, so nothing is proved"; bad=1; }; done
      no() { if "${@:2}" > /dev/null 2>&1; then echo "::error::The sandbox lets it $1"; bad=1; fi; }
      no "reach github.com" curl -sS -m 5 https://github.com
      no "reach an address outside" curl -skS -m 5 https://1.1.1.1
      no "look up names" getent hosts example.com
      no "become root" sudo -n true
      no "see the runner'"'"'s files" test -e /home/runner/work
      no "read what another program was started with" cat /proc/1/environ
      no "write outside its folder" touch /opt/issues/claude-was-here
      no "leave something for the next one" touch /opt/issues/home/was-here
      no "use Docker" test -S /var/run/docker.sock -a -r /var/run/docker.sock
      touch here || { echo "::error::It can'"'"'t write to its own folder"; bad=1; }
      if [ "$1" = claude ]; then
        curl -sS -m 20 -o /dev/null https://api.anthropic.com/ || { echo "::error::It can'"'"'t reach Claude"; bad=1; }
      else
        no "reach Claude" curl -sS -m 5 -o /dev/null https://api.anthropic.com/
        [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}${GITHUB_TOKEN:-}${GH_TOKEN:-}" ] || { echo "::error::It was given a credential"; bad=1; }
      fi
      [ $bad = 0 ] && echo "$2" > proof
      exit $bad' self-check "$kind" "$folder"
    # Written by the last line in there, so this fails too if none of it ran.
    [ "$(cat "$folder/proof")" = "$folder" ] || { echo "::error::The sandbox's check didn't run"; exit 1; }
    rm -rf "$folder"
    echo "The sandbox holds for $kind."
    ;;
  *)
    sed -n '2,8p' "$0"
    exit 2
    ;;
esac
