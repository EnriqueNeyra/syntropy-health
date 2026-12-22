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
# empty environment, and everything it started is gone when it ends.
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
  local status=0
  sudo chown -hR issues:issues "$folder"
  # Without --expand-environment=no, systemd would fill in ${...} in the command itself.
  sudo --preserve-env=CLAUDE_CODE_OAUTH_TOKEN,ANTHROPIC_API_KEY,CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC \
    systemd-run --quiet --collect --wait --pipe --service-type=exec --expand-environment=no "${given[@]}" \
      --setenv=HOME="$HOME_OF_IT/home" --setenv=PATH=/usr/local/bin:/usr/bin:/bin --setenv=LANG=C.UTF-8 \
      -p User=issues -p Group=issues -p "WorkingDirectory=$folder" -p "RuntimeMaxSec=$seconds" "${reach[@]}" \
      -p ProtectSystem=strict -p "ReadWritePaths=$folder $HOME_OF_IT/home" -p ProtectHome=yes -p PrivateTmp=yes \
      -p "InaccessiblePaths=-/run/dbus -/run/systemd/resolve -/run/docker.sock -/var/run/docker.sock -/run/containerd" \
      -p NoNewPrivileges=yes -p CapabilityBoundingSet= -p PrivateDevices=yes -p ProtectProc=invisible \
      -p ProtectKernelTunables=yes -p ProtectKernelModules=yes -p ProtectKernelLogs=yes -p ProtectControlGroups=yes \
      -p ProtectClock=yes -p ProtectHostname=yes -p RestrictNamespaces=yes -p RestrictSUIDSGID=yes -p RestrictRealtime=yes \
      -p LockPersonality=yes -p "RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6 AF_NETLINK" \
      -p SystemCallFilter=@system-service -p SystemCallErrorNumber=EPERM -p TasksMax=2000 -p MemoryMax=12G \
      -- "$@" || status=$?
  sudo chown -hR "$(id -u):$(id -g)" "$folder"
  return "$status"
}

case "${1:-}" in
  setup)
    sudo useradd --system --shell /usr/sbin/nologin --home-dir "$HOME_OF_IT/home" issues
    sudo mkdir -p "$HOME_OF_IT/home" "$HOME_OF_IT/work"
    sudo chown issues:issues "$HOME_OF_IT/home"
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
      no() { if "${@:2}" > /dev/null 2>&1; then echo "::error::The sandbox lets it $1"; bad=1; fi; }
      no "reach github.com" curl -sS -m 5 https://github.com
      no "reach an address outside" curl -skS -m 5 https://1.1.1.1
      no "look up names" getent hosts example.com
      no "become root" sudo -n true
      no "see the runner'"'"'s files" test -e /home/runner/work
      no "write outside its folder" touch /opt/issues/claude-was-here
      no "use Docker" test -S /var/run/docker.sock -a -r /var/run/docker.sock
      touch here || { echo "::error::It can'"'"'t write to its own folder"; bad=1; }
      if [ "$1" = claude ]; then
        curl -sS -m 20 -o /dev/null https://api.anthropic.com/ || { echo "::error::It can'"'"'t reach Claude"; bad=1; }
      else
        no "reach Claude" curl -sS -m 5 -o /dev/null https://api.anthropic.com/
        [ -z "${CLAUDE_CODE_OAUTH_TOKEN:-}${ANTHROPIC_API_KEY:-}${GITHUB_TOKEN:-}${GH_TOKEN:-}" ] || { echo "::error::It was given a credential"; bad=1; }
      fi
      exit $bad' self-check "$kind"
    rm -rf "$folder"
    echo "The sandbox holds for $kind."
    ;;
  *)
    sed -n '2,8p' "$0"
    exit 2
    ;;
esac
