#!/usr/bin/env bash
# Bounded, signature-verified Ubuntu package recovery without rewriting host sources.
set -euo pipefail
if [[ $# -eq 0 ]]; then
  echo 'Usage: install-runner-packages.sh PACKAGE ...' >&2
  exit 2
fi
missing=()
for package in "$@"; do
  if [[ ! "$package" =~ ^[a-z0-9][a-z0-9+.-]*$ ]]; then
    echo "Invalid package name: $package" >&2
    exit 2
  fi
  if [[ "$(dpkg-query -W -f='${Status}' "$package" 2>/dev/null || true)" != 'install ok installed' ]]; then
    missing+=("$package")
  fi
done
if [[ ${#missing[@]} -eq 0 ]]; then
  echo 'Required runner packages are already installed; skipping apt.'
  exit 0
fi
# apt helpers use select(); avoid inherited runner descriptors and prefer IPv4.
# Never disable TLS or repository signature checks to work around network failures.
apt_options=(-o Acquire::Retries=1 -o Acquire::ForceIPv4=true
  -o Acquire::http::Timeout=15 -o Acquire::https::Timeout=15
  -o DPkg::Lock::Timeout=30 -o Acquire::Languages=none)
run_apt() {
  sudo env DEBIAN_FRONTEND=noninteractive python3 - "$@" <<'PY'
import os, signal, subprocess, sys
process = subprocess.Popen(['apt-get', *sys.argv[1:]], close_fds=True,
                           start_new_session=True)
try:
    sys.exit(process.wait(timeout=90))
except subprocess.TimeoutExpired:
    os.killpg(process.pid, signal.SIGTERM)
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        os.killpg(process.pid, signal.SIGKILL)
        process.wait()
    print('apt operation exceeded its 90-second deadline', file=sys.stderr)
    sys.exit(124)
PY
}
install_packages() {
  run_apt "${apt_options[@]}" install -y --no-install-recommends "${missing[@]}"
}
# Preserve a fast path for usable runner indexes and the runner-selected mirror.
if install_packages; then exit 0; fi

# Dedicated sources avoid unrelated repositories and include universe (ffmpeg).
# Two distinct official endpoints: never retry a failed archive exclusively.
# RUNNER_OS_RELEASE is a read-only fixture override for shell regression tests.
. "${RUNNER_OS_RELEASE:-/etc/os-release}"
if [[ "${ID:-}" != ubuntu || ! "${VERSION_CODENAME:-}" =~ ^[a-z]+$ ]]; then
  echo 'Package recovery requires a supported Ubuntu release.' >&2
  exit 1
fi
index_sources="$(mktemp -d)"
trap 'rm -rf "$index_sources"' EXIT
chmod 755 "$index_sources"
apt_options+=(-o Dir::Etc::sourcelist=/dev/null -o "Dir::Etc::sourceparts=$index_sources")
for mirror in https://archive.ubuntu.com/ubuntu https://azure.archive.ubuntu.com/ubuntu; do
  cat > "$index_sources/ubuntu.sources" <<EOF
Types: deb
URIs: $mirror
Suites: $VERSION_CODENAME ${VERSION_CODENAME}-updates ${VERSION_CODENAME}-security
Components: main universe restricted multiverse
Signed-By: /usr/share/keyrings/ubuntu-archive-keyring.gpg
EOF
  chmod 644 "$index_sources/ubuntu.sources"
  echo "Refreshing Ubuntu package indexes via $mirror"
  if run_apt "${apt_options[@]}" -o APT::Update::Error-Mode=any update && install_packages; then
    exit 0
  fi
  echo "Package recovery via $mirror failed; trying the next official endpoint."
done
echo '::error::Required Ubuntu packages unavailable after bounded mirror recovery; generated media checkpoints are preserved. Resume with the saved run ID on a fresh runner.' >&2
exit 1
