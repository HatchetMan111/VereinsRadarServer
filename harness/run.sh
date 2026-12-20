#!/usr/bin/env bash
# =============================================================================
#  🧪 VereinsRadar-Proxmox – Mock-Harness
#  Testet install/vereinsradar.sh End-to-End gegen eine gemockte Proxmox-Umgebung:
#   - `unshare -rm` mappt den Harness-User auf root (EUID-Prüfung des Scripts)
#   - pct/qm/pveam/pvesm/pvesh/curl/sleep als Mocks (Fakebin), echte Binaries
#     per Symlink (env -i, um Profil-Funktionen wie grep→ugrep zu meiden)
#   - Getestet: --help, Argument-Validierung, Install (Happy Path, Storage-
#     Wahl Thin vor dir, arch-bewusste Template-Auswahl, In-Container-Setup-
#     Aufruf, Frontend-/Health-Verifikation, Summary), Idempotenz, --force,
#     --update (inkl. Port-Erhalt), --status, --uninstall, DNS-Fallback,
#     Fehlerkette, explizite Optionen, belegte IDs.
#  Usage: bash harness/run.sh [-v]   (Exit 0 = alle Cases grün)
# =============================================================================
set -Eeuo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$SCRIPT_DIR/.." && pwd)"
INSTALLER="$REPO_ROOT/install/vereinsradar.sh"
[[ -f "$INSTALLER" ]] || { echo "✘ Installer fehlt: $INSTALLER"; exit 1; }

WORK_DIR="$(mktemp -d /tmp/vereinsradar-harness.XXXXXX)"
KEEP="${HARNESS_KEEP:-0}"
cleanup() {
  if [[ "$KEEP" == "1" ]]; then echo "(Behalten: $WORK_DIR)"; else rm -rf "$WORK_DIR"; fi
}
trap cleanup EXIT

STATE="$WORK_DIR/state"
HOSTBIN="$WORK_DIR/bin-host"
mkdir -p "$STATE" "$HOSTBIN"
export MOCK_STATE_DIR="$STATE"
export REPO_ROOT

PASS=0; FAIL=0; CUR=""; OUT=""; RC=0; CASE_DIR=""

pass() { PASS=$((PASS+1)); echo "  ✔ $CUR – $1"; return 0; }
fail() { FAIL=$((FAIL+1)); echo "  ✘ $CUR – $1"; [[ -n "${2:-}" ]] && echo "      ↳ $2"; return 0; }
t() { CUR="$1"; CASE_DIR=$(mktemp -d "$WORK_DIR/case.XXXXXX"); echo "→ $CUR"; }

# ── Echte Binaries in die Fakebin verlinken ─────────────────────────────────
realbin() { env -i /bin/sh -c "command -v $1" || { echo "✘ real binary fehlt: $1" >&2; exit 1; }; }
link_real() {
  local dest="$1"; shift
  local b
  for b in "$@"; do ln -sf "$(realbin "$b")" "$dest/$b"; done
}
link_real "$HOSTBIN" bash sh env awk sed grep cut head tail tr od mktemp tee openssl \
  seq cat mv cp rm mkdir chmod dirname basename sort uniq readlink date printf ls touch stat wc install

# ── Mock-Binaries ───────────────────────────────────────────────────────────
cat > "$WORK_DIR/mock-sleep" <<'MOCK'
#!/usr/bin/env bash
exit 0
MOCK
chmod +x "$WORK_DIR/mock-sleep"
ln -sf "$WORK_DIR/mock-sleep" "$HOSTBIN/sleep"

cat > "$WORK_DIR/mock-pct" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
mkdir -p "$STATE"
cmd="${1:-}"; shift || true
printf 'pct %s %s\n' "$cmd" "$*" >> "$STATE/calls.log"

case "$cmd" in
  list)
    echo "VMID       Status     Lock         Name"
    echo "--------------------------------------------"
    cat "$STATE/list.txt" 2>/dev/null || true
    ;;
  status)
    id="${1:-}"
    if [[ -f "$STATE/$id.status" ]]; then
      printf 'status: %s\n' "$(cat "$STATE/$id.status")"
      exit 0
    fi
    if grep -q "^$id " "$STATE/list.txt" 2>/dev/null; then
      echo "status: running"
      exit 0
    fi
    exit 255
    ;;
  create)
    id="${1:-}"; shift || true
    hostname="vereinsradar"; rootfs=""
    args=("$@")
    for ((i = 0; i < ${#args[@]}; i++)); do
      case "${args[$i]}" in
        --hostname) hostname="${args[$((i + 1))]:-}" ;;
        --rootfs)   rootfs="${args[$((i + 1))]:-}" ;;
      esac
    done
    if [[ -f "$STATE/create_fail" ]]; then echo "mock: pct create absichtlich fehlgeschlagen" >&2; exit 1; fi
    echo "running" > "$STATE/$id.status"
    echo "10.120.5.$((id % 250 + 1))" > "$STATE/$id.ip"
    echo "$id running - $hostname" >> "$STATE/list.txt"
    printf '%s\n' "$rootfs" > "$STATE/$id.rootfs"
    ;;
  start)
    id="${1:-}"
    echo "running" > "$STATE/$id.status"
    sed -i "s/^\($id\) stopped /\1 running /" "$STATE/list.txt" 2>/dev/null || true
    ;;
  stop)
    id="${1:-}"
    echo "stopped" > "$STATE/$id.status"
    sed -i "s/^\($id\) running /\1 stopped /" "$STATE/list.txt" 2>/dev/null || true
    ;;
  destroy)
    id="${1:-}"
    if [[ -f "$STATE/destroy_fail" ]]; then exit 1; fi
    sed -i "/^$id /d" "$STATE/list.txt" 2>/dev/null || true
    rm -f "$STATE/$id.status" "$STATE/$id.ip" "$STATE/$id.service-active" \
          "$STATE/$id.env" "$STATE/$id.version" "$STATE/$id.rootfs"
    ;;
  push)
    src="${2:-}"; dst="${3:-}"
    mkdir -p "$STATE/pushed"
    cp "$src" "$STATE/pushed/$(basename "$dst")"
    ;;
  config)
    echo "rootfs: local-lvm:4"
    ;;
  exec)
    id="${1:-}"; shift || true
    if [[ "${1:-}" == "--" ]]; then shift; fi
    if [[ "${1:-}" == "env" ]]; then
      shift
      while [[ $# -gt 0 && "$1" == *=* ]]; do export "$1"; shift; done
    fi
    cmd2="${1:-}"; shift || true
    case "$cmd2" in
      hostname)
        if [[ -f "$STATE/no_hostname_ip" ]]; then exit 0; fi
        cat "$STATE/$id.ip" 2>/dev/null || echo "10.120.5.$((id % 250 + 1))"
        ;;
      getent)
        if [[ -f "$STATE/dns-broken" && ! -f "$STATE/dns-fixed" ]]; then exit 2; fi
        exit 0
        ;;
      bash)
        script="${2:-}"
        if [[ "$script" == *"setup-inner.sh"* ]]; then
          if [[ -f "$STATE/setup_fail" ]]; then echo "mock: setup-inner.sh fehlgeschlagen" >&2; exit 1; fi
          if [[ -f "$STATE/no_static" ]]; then rm -f "$STATE/$id.static"; else touch "$STATE/$id.static"; fi
          echo "1.0.0" > "$STATE/$id.version"
          printf 'VR_PORT=%s\nVR_DATA_DIR=/var/lib/vereinsradar\nVR_DB_PATH=/var/lib/vereinsradar/vereinsradar.db\nVR_FRONTEND_DIST=/opt/vereinsradar/frontend/dist\n' "${PORT:-8793}" > "$STATE/$id.env"
          touch "$STATE/$id.service-active"
          echo "mock: setup-inner.sh ausgeführt (Port ${PORT:-?}, TZ ${TZ_NAME:-?}, Quelle ${SOURCE_TARBALL_URL:-?})"
          exit 0
        fi
        if [[ "$script" == *"dhclient-enter-hooks"* ]]; then exit 0; fi
        exit 0
        ;;
      sh)
        script="${2:-}"
        if [[ "$script" == *"nameserver"* && "$script" == *"resolv.conf"* ]]; then
          touch "$STATE/dns-fixed"
          exit 0
        fi
        if [[ "$script" == *".env.runtime"* ]]; then
          cat "$STATE/$id.env" 2>/dev/null || true
          exit 0
        fi
        if [[ "$script" == *".version"* ]]; then
          cat "$STATE/$id.version" 2>/dev/null || true
          exit 0
        fi
        if [[ "$script" == *"du -sh"* ]]; then
          echo "512K"
          exit 0
        fi
        if [[ "$script" == *"journalctl"* || "$script" == *"ss -tlnp"* ]]; then
          echo "mock: keine Listener/Logs"
          exit 0
        fi
        echo "mock sh"
        ;;
      systemctl)
        sub="${1:-}"
        if [[ "$sub" == "is-active" ]]; then
          quiet=0
          for a in "$@"; do [[ "$a" == "--quiet" ]] && quiet=1; done
          if [[ -f "$STATE/$id.service-active" ]]; then
            [[ "$quiet" == "0" ]] && echo "active"
            exit 0
          fi
          [[ "$quiet" == "0" ]] && echo "inactive"
          exit 3
        fi
        echo "mock systemctl $*"
        ;;
      test)
        if [[ "$*" == *"frontend/dist/index.html"* ]]; then
          if [[ -f "$STATE/no_static" || ! -f "$STATE/$id.static" ]]; then exit 1; fi
          exit 0
        fi
        exit 0
        ;;
      curl)
        if [[ "$*" == *"%{http_code}"* ]]; then
          if [[ -f "$STATE/health_fail" ]]; then echo "000"; else echo "200"; fi
          exit 0
        fi
        exit 0
        ;;
      journalctl)
        echo "mock journalctl: keine Einträge"
        ;;
      *)
        echo "mock pct exec($id): $cmd2 $*"
        ;;
    esac
    ;;
  *)
    echo "mock pct: $cmd $*"
    ;;
esac
exit 0
MOCK
chmod +x "$WORK_DIR/mock-pct"
ln -sf "$WORK_DIR/mock-pct" "$HOSTBIN/pct"

cat > "$WORK_DIR/mock-qm" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
cmd="${1:-}"; shift || true
printf 'qm %s %s\n' "$cmd" "$*" >> "$STATE/calls.log"
case "$cmd" in
  status)
    id="${1:-}"
    if grep -q "^$id " "$STATE/qm-list.txt" 2>/dev/null; then echo "status: stopped"; exit 0; fi
    exit 255
    ;;
  list)
    echo "      VMID NAME                 STATUS     MEM(MB)    BOOTDISK(GB) PID"
    cat "$STATE/qm-list.txt" 2>/dev/null || true
    ;;
esac
exit 0
MOCK
chmod +x "$WORK_DIR/mock-qm"
ln -sf "$WORK_DIR/mock-qm" "$HOSTBIN/qm"

cat > "$WORK_DIR/mock-pveam" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
printf 'pveam %s\n' "$*" >> "$STATE/calls.log"
case "${1:-}" in
  list)
    cat "$STATE/templates.list" 2>/dev/null || true
    ;;
  available)
    if [[ -f "$STATE/templates.avail" ]]; then
      while IFS= read -r tpl; do
        [[ -n "$tpl" ]] && printf 'system  %s\n' "$tpl"
      done < "$STATE/templates.avail"
    fi
    ;;
  update)
    exit 0
    ;;
  download)
    tpl="${3:-}"
    if [[ -n "$tpl" ]]; then echo "local:vztmpl/$tpl" >> "$STATE/templates.list"; fi
    ;;
esac
exit 0
MOCK
chmod +x "$WORK_DIR/mock-pveam"
ln -sf "$WORK_DIR/mock-pveam" "$HOSTBIN/pveam"

cat > "$WORK_DIR/mock-pvesm" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
printf 'pvesm %s\n' "$*" >> "$STATE/calls.log"
if [[ "${1:-}" == "status" ]]; then
  echo "Name             Type     Status           Total            Used       Available        %"
  if [[ -f "$STATE/storage.txt" ]]; then
    while read -r n t _rest; do
      [[ -n "$n" ]] && echo "$n $t active 100 10 90 10%"
    done < "$STATE/storage.txt"
  fi
fi
exit 0
MOCK
chmod +x "$WORK_DIR/mock-pvesm"
ln -sf "$WORK_DIR/mock-pvesm" "$HOSTBIN/pvesm"

cat > "$WORK_DIR/mock-pvesh" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
printf 'pvesh %s\n' "$*" >> "$STATE/calls.log"
if [[ "$*" == *"nextid"* ]]; then printf '"200"\n'; fi
exit 0
MOCK
chmod +x "$WORK_DIR/mock-pvesh"
ln -sf "$WORK_DIR/mock-pvesh" "$HOSTBIN/pvesh"

cat > "$WORK_DIR/mock-curl" <<'MOCK'
#!/usr/bin/env bash
set -u
STATE="${MOCK_STATE_DIR:?}"
printf 'curl %s\n' "$*" >> "$STATE/calls.log"
if [[ "$*" == *"%{http_code}"* ]]; then
  if [[ -f "$STATE/host_curl_fail" || -f "$STATE/health_fail" ]]; then echo "000"; else echo "200"; fi
  exit 0
fi
out=""; prev=""
for a in "$@"; do
  if [[ "$prev" == "-o" ]]; then out="$a"; fi
  prev="$a"
done
if [[ -n "$out" && "$out" != "/dev/null" ]]; then
  echo "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItestkey test@example" > "$out"
fi
exit 0
MOCK
chmod +x "$WORK_DIR/mock-curl"
ln -sf "$WORK_DIR/mock-curl" "$HOSTBIN/curl"

# Root simulieren (unshare -rm), PATH mit den Mocks voranstellen.
export PATH="$HOSTBIN:$PATH"
if [[ "$(id -u)" -ne 0 ]] && command -v unshare >/dev/null 2>&1 && unshare -rm true 2>/dev/null; then
  RUN_PREFIX=(unshare -rm bash "$INSTALLER")
else
  RUN_PREFIX=(bash "$INSTALLER")
fi

# ── Zustand & Assertions ────────────────────────────────────────────────────
reset_state() {
  rm -rf "$STATE"
  mkdir -p "$STATE"
  : > "$STATE/list.txt"
  : > "$STATE/qm-list.txt"
  : > "$STATE/calls.log"
  : > "$STATE/templates.list"
  printf 'debian-12-standard_12.12-1_amd64.tar.zst\ndebian-13-standard_13.2-1_amd64.tar.zst\n' > "$STATE/templates.avail"
  printf 'local dir\nlocal-lvm lvmthin\n' > "$STATE/storage.txt"
}

run() {
  OUT="$CASE_DIR/out-$RANDOM.log"
  set +e
  "${RUN_PREFIX[@]}" "$@" >"$OUT" 2>&1 </dev/null
  RC=$?
  set -e
}

assert_exit() {
  if [[ "$RC" == "$1" ]]; then pass "exit=$RC"; else fail "exit=$RC (erwartet $1)"; fi
}
assert_nonzero() {
  if [[ "$RC" != "0" ]]; then pass "exit=$RC (≠0)"; else fail "exit=0 (Fehler erwartet)"; fi
}
assert_out() {
  if /bin/grep -qF -- "$1" "$OUT" 2>/dev/null; then pass "Ausgabe enthält: $1"; else fail "Ausgabe enthält NICHT: $1"; fi
}
assert_oregex() {
  if /bin/grep -qE -- "$1" "$OUT" 2>/dev/null; then pass "Ausgabe matcht: $1"; else fail "Ausgabe matcht NICHT: $1"; fi
}
assert_no_out() {
  if /bin/grep -qF -- "$1" "$OUT" 2>/dev/null; then fail "Ausgabe enthält (sollte nicht): $1"; else pass "Ausgabe enthält nicht: $1"; fi
}
assert_calls() {
  local want="$1" needle="$2" got=0
  got=$(/bin/grep -cF -- "$needle" "$STATE/calls.log" 2>/dev/null || true)
  if (( got >= want )); then pass "Calls ≥${want}: ${needle} (ist ${got})"; else fail "Calls <${want}: ${needle} (ist ${got})"; fi
}
assert_no_calls() {
  local needle="$1" got=0
  got=$(/bin/grep -cF -- "$needle" "$STATE/calls.log" 2>/dev/null || true)
  if (( got == 0 )); then pass "keine Calls: ${needle}"; else fail "Calls vorhanden (sollte 0): ${needle} (ist ${got})"; fi
}
assert_file() {
  if [[ -f "$1" ]]; then pass "Datei: ${1#"$WORK_DIR"/}"; else fail "Datei fehlt: ${1#"$WORK_DIR"/}"; fi
}
assert_fcontains() {
  if [[ -f "$1" ]] && /bin/grep -qF -- "$2" "$1"; then pass "$(basename "$1") enthält: $2"; else fail "$(basename "$1") enthält NICHT: $2"; fi
}

# ══════════════════════════ A. Hilfe & Validierung ══════════════════════════
t "A1 --help"
reset_state
run --help
assert_exit 0
assert_out "VereinsRadar – Proxmox-VE-Installer"
assert_out "--update"
assert_out "--non-interactive"
assert_out "--status"
assert_out "--uninstall"

t "A2 ungültiger Port"
reset_state
run --port 80 --yes
assert_nonzero
assert_out "Ungültiger Port"

t "A3 ungültige CT-ID"
reset_state
run --id abc --yes
assert_nonzero
assert_out "muss numerisch"

t "A4 ungültige statische IP (ohne CIDR)"
reset_state
run --ip 192.168.1.50 --yes
assert_nonzero
assert_out "Ungültige statische IP"

t "A5 Gateway ohne IP"
reset_state
run --gateway 192.168.1.1 --yes
assert_nonzero
assert_out "erfordert eine statische IP"

t "A6 unbekannte Option"
reset_state
run --gibtsnicht --yes
assert_nonzero
assert_out "Unbekannte Option"

t "A7 Disk zu klein"
reset_state
run --rootfs 2 --yes
assert_nonzero
assert_out "Disk muss mindestens 4 GB"

t "A8 ungültiger Hostname"
reset_state
run --hostname "Bad_Host" --yes
assert_nonzero
assert_out "Ungültiger Hostname"

t "A9 ungültige Zeitzone"
reset_state
run --tz "bad zone;" --yes
assert_nonzero
assert_out "Ungültige Zeitzone"

t "A10 nicht-numerische RAM-Angabe"
reset_state
run --memory abc --yes
assert_nonzero
assert_out "Ungültiger Wert für RAM"

# ══════════════════════════ B. Status/Uninstall ohne CT ═════════════════════
t "B1 --status ohne Container"
reset_state
run --status
assert_exit 0
assert_out "Kein Container mit Hostname"

t "B2 --uninstall ohne Container"
reset_state
run --uninstall --yes
assert_exit 0
assert_out "nichts zu tun"

# ══════════════════════════ C. Happy-Path-Installation ══════════════════════
t "C1 Installation (Defaults, --yes)"
reset_state
run --yes
assert_exit 0
assert_out "Container 200 erstellt"
assert_calls 1 "pveam download local debian-13-standard_13.2-1_amd64.tar.zst"
assert_calls 1 "pct create 200 local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst"
assert_calls 1 "--hostname vereinsradar"
assert_calls 1 "--cores 2"
assert_calls 1 "--memory 2048"
assert_calls 1 "--swap 1024"
assert_calls 1 "--rootfs local-lvm:8"
assert_calls 1 "--net0 name=eth0,bridge=vmbr0,ip=dhcp"
assert_calls 1 "--unprivileged 1"
assert_calls 1 "--features nesting=1,keyctl=1"
assert_calls 1 "--onboot 1"
assert_calls 1 "--start 1"
assert_calls 1 "--password"
assert_no_calls "--ssh-public-keys"
assert_calls 1 "pct push 200"
assert_file "$STATE/pushed/setup-inner.sh"
if bash -n "$STATE/pushed/setup-inner.sh" 2>/dev/null; then
  pass "gepushtes setup-inner.sh syntaktisch gültig"
else
  fail "gepushtes setup-inner.sh hat Syntaxfehler"
fi
assert_fcontains "$STATE/pushed/setup-inner.sh" "apt_get install"
assert_fcontains "$STATE/pushed/setup-inner.sh" "python3 -m venv"
assert_fcontains "$STATE/pushed/setup-inner.sh" "pip install"
assert_fcontains "$STATE/pushed/setup-inner.sh" "npm run build"
assert_fcontains "$STATE/pushed/setup-inner.sh" "useradd --system --home-dir /var/lib/vereinsradar"
assert_fcontains "$STATE/pushed/setup-inner.sh" "VR_PORT=\${PORT}"
assert_fcontains "$STATE/pushed/setup-inner.sh" "systemctl restart vereinsradar"
assert_fcontains "$STATE/pushed/setup-inner.sh" "VR_FRONTEND_DIST=/opt/vereinsradar/frontend/dist"
assert_fcontains "$STATE/pushed/setup-inner.sh" "curl -fsS -o /dev/null --max-time 2 \"http://127.0.0.1:\${PORT}/health\""
assert_fcontains "$STATE/pushed/setup-inner.sh" "timedatectl set-timezone"
assert_calls 1 "pct exec 200 -- env PORT=8793"
assert_calls 1 "SOURCE_TARBALL_URL=https://codeload.github.com/HatchetMan111/VereinsRadarServer/tar.gz/refs/heads/main"
assert_calls 1 "NODE_MIN_MAJOR=18"
assert_calls 1 "TZ_NAME=Europe/Berlin"
assert_out "DNS im Container funktioniert"
assert_out "Service vereinsradar läuft"
assert_out "Frontend-Build vorhanden"
assert_out "Web-UI/API antwortet im Container"
assert_out "Vom Host erreichbar: http://10.120.5.201:8793 (HTTP 200)"
assert_out "VereinsRadar ist bereit"
assert_out "Web-UI:      http://10.120.5.201:8793"
assert_out "VereinsRadar: v1.0.0 (HatchetMan111/VereinsRadarServer)"
assert_out "Ressourcen:  2 vCPU, 2048 MB RAM, 8 GB Disk (local-lvm)"
assert_out "Update:"
assert_out "Deinstall:"
assert_out "max. 60 Abrufe/Stunde"

t "C2 Unit-Datei (deploy/vereinsradar.service)"
if [[ -f "$REPO_ROOT/deploy/vereinsradar.service" ]]; then
  pass "deploy/vereinsradar.service vorhanden"
else
  fail "deploy/vereinsradar.service fehlt"
fi
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "User=vereinsradar"
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "EnvironmentFile=/opt/vereinsradar/.env.runtime"
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "ExecStart=/opt/vereinsradar/.venv/bin/uvicorn vereinsradar.main:app --host 0.0.0.0 --port \${VR_PORT}"
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "Restart=always"
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "After=network-online.target"
assert_fcontains "$REPO_ROOT/deploy/vereinsradar.service" "ReadWritePaths=/var/lib/vereinsradar"

# ══════════════════════════ D. Idempotenz & --force ═════════════════════════
t "D1 zweiter Install ohne --force bricht ab"
: > "$STATE/calls.log"
run --yes
assert_nonzero
assert_out "existiert bereits"
assert_no_calls "pct create"

t "D2 --force löscht vorhandenen CT und legt neu an"
: > "$STATE/calls.log"
run --yes --force
assert_exit 0
assert_calls 1 "pct destroy 200 --purge"
assert_calls 1 "pct create 200"
assert_calls 1 "pct stop 200"
assert_out "Container 200 erstellt"
assert_out "VereinsRadar ist bereit"

# ══════════════════════════ E. --update ═════════════════════════════════════
t "E1 --update nutzt bestehenden CT und behält Port"
printf 'VR_PORT=9123\nVR_DATA_DIR=/var/lib/vereinsradar\n' > "$STATE/200.env"
: > "$STATE/calls.log"
run --update --yes
assert_exit 0
assert_out "Update VereinsRadar"
assert_out "Update abgeschlossen"
assert_out "http://10.120.5.201:9123"
assert_calls 1 "pct exec 200 -- env PORT=9123"
assert_no_calls "pct create"
assert_no_calls "pveam download"
assert_out "blieben erhalten"

t "E2 --update startet gestoppten CT"
echo "stopped" > "$STATE/200.status"
sed -i 's/^200 running /200 stopped /' "$STATE/list.txt"
: > "$STATE/calls.log"
run --update --yes
assert_exit 0
assert_calls 1 "pct start 200"
assert_out "Update abgeschlossen"

t "E3 --update ohne Container"
reset_state
run --update --yes
assert_nonzero
assert_out "Kein Container mit Hostname"

t "E4 --update mit --port überschreibt erkannten Port"
reset_state
run --yes
printf 'VR_PORT=9123\n' > "$STATE/200.env"
: > "$STATE/calls.log"
run --update --yes --port 9000
assert_exit 0
assert_calls 1 "pct exec 200 -- env PORT=9000"
assert_out "http://10.120.5.201:9000"

# ══════════════════════════ F. --status ═════════════════════════════════════
t "F1 --status (CT läuft)"
reset_state
run --yes
: > "$CASE_DIR/status-out.log"
OUT="$CASE_DIR/status-out.log"
set +e
"${RUN_PREFIX[@]}" --status >"$OUT" 2>&1 </dev/null
RC=$?
set -e
assert_exit 0
assert_out "Container:  200 (vereinsradar) – running"
assert_out "Service:    vereinsradar läuft (Port 8793)"
assert_out "Version:    VereinsRadar v1.0.0"
assert_out "Web-UI:     http://10.120.5.201:8793  (HTTP 200)"
assert_out "Daten:      /var/lib/vereinsradar (512K)"

t "F2 --status (CT gestoppt)"
echo "stopped" > "$STATE/200.status"
sed -i 's/^200 running /200 stopped /' "$STATE/list.txt"
run --status
assert_exit 0
assert_out "nicht gestartet"
assert_out "pct start 200"

# ══════════════════════════ G. --uninstall ══════════════════════════════════
t "G1 --uninstall ohne --yes (keine Bestätigung)"
echo "running" > "$STATE/200.status"
sed -i 's/^200 stopped /200 running /' "$STATE/list.txt"
run --uninstall
assert_nonzero
assert_out "Keine Bestätigung erhalten"
if /bin/grep -q "^200 " "$STATE/list.txt"; then pass "Container nach Abbruch noch vorhanden"; else fail "Container wurde ungefragt gelöscht"; fi

t "G2 --uninstall --yes löscht Container"
: > "$STATE/calls.log"
run --uninstall --yes
assert_exit 0
assert_out "gelöscht"
assert_calls 1 "pct destroy 200 --purge"
run --status
assert_exit 0
assert_out "Kein Container mit Hostname"

# ══════════════════════════ H. Storage-Auswahl ══════════════════════════════
t "H1 kein Thin-Pool → Fallback local mit Warnung"
reset_state
printf 'local dir\n' > "$STATE/storage.txt"
run --yes
assert_exit 0
assert_out "Kein Thin-Pool verfügbar"
assert_calls 1 "--rootfs local:8"

t "H2 expliziter Storage nicht unterstützt"
reset_state
run --storage nope --yes
assert_nonzero
assert_out "existiert nicht oder unterstützt kein rootdir"
assert_no_calls "pct create"

t "H3 expliziter Storage local"
reset_state
run --storage local --yes
assert_exit 0
assert_out "Storage (explizit): local"
assert_calls 1 "--rootfs local:8"

t "H4 Thin-Pool wird trotz local-dir an erster Stelle gewählt"
reset_state
printf 'local dir\nlocal-lvm lvmthin\n' > "$STATE/storage.txt"
run --yes
assert_exit 0
assert_out "Storage automatisch gewählt: local-lvm (Thin-Pool)"
assert_calls 1 "--rootfs local-lvm:8"

# ══════════════════════════ I. Template-Auswahl ═════════════════════════════
t "I1 vorhandenes Debian-13-Template wird ohne Download genutzt"
reset_state
echo "local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst" > "$STATE/templates.list"
run --yes
assert_exit 0
assert_out "Template (vorhanden): local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst"
assert_no_calls "pveam download"
assert_calls 1 "pct create 200 local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst"

t "I2 nur Debian-12 verfügbar → Fallback auf 12"
reset_state
echo "debian-12-standard_12.12-1_amd64.tar.zst" > "$STATE/templates.avail"
run --yes
assert_exit 0
assert_calls 1 "pveam download local debian-12-standard_12.12-1_amd64.tar.zst"
assert_calls 1 "pct create 200 local:vztmpl/debian-12-standard_12.12-1_amd64.tar.zst"

t "I3 falsche Architektur (nur arm64) → klarer Abbruch, kein Download"
reset_state
echo "debian-13-standard_13.2-1_arm64.tar.zst" > "$STATE/templates.avail"
run --yes
assert_nonzero
assert_out "für Architektur 'amd64'"
assert_out "Kein Fallback auf fremde Architektur"
assert_no_calls "pveam download"
assert_no_calls "pct create"

t "I4 vorhandenes arm64-Template wird auf x86_64 ignoriert"
reset_state
echo "local:vztmpl/debian-13-standard_13.2-1_arm64.tar.zst" > "$STATE/templates.list"
run --yes
assert_exit 0
assert_out "Template geladen: local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst"

# ══════════════════════════ J. Explizite Optionen ══════════════════════════
t "J1 alle Optionen explizit"
reset_state
printf 'ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAItestkey test@example\n' > "$CASE_DIR/id_ed25519.pub"
run --yes --id 215 --hostname mein-radar --port 9123 --cores 1 --memory 1024 \
    --rootfs 6 --swap 256 --ip 192.168.1.50/24 --gateway 192.168.1.1 \
    --password Geheim123 --storage local --bridge vmbr1 \
    --sshkey "$CASE_DIR/id_ed25519.pub" --tz Europe/Vienna
assert_exit 0
assert_calls 1 "pct create 215 local:vztmpl/debian-13-standard_13.2-1_amd64.tar.zst"
assert_calls 1 "--hostname mein-radar"
assert_calls 1 "--cores 1"
assert_calls 1 "--memory 1024"
assert_calls 1 "--swap 256"
assert_calls 1 "--rootfs local:6"
assert_calls 1 "--net0 name=eth0,bridge=vmbr1,ip=192.168.1.50/24,gw=192.168.1.1"
assert_calls 1 "--password Geheim123"
assert_calls 1 "--ssh-public-keys"
assert_calls 1 "pct exec 215 -- env PORT=9123"
assert_calls 1 "TZ_NAME=Europe/Vienna"
assert_out "http://192.168.1.50:9123"
assert_out "Geheim123"
assert_out "VereinsRadar: v1.0.0"
assert_out "SSH-Public-Key wird in den Container installiert"

t "J2 --privileged setzt unprivileged=0"
reset_state
run --yes --privileged
assert_exit 0
assert_calls 1 "--unprivileged 0"
assert_out "unprivileged=0"

t "J3 Optionen mit =-Schreibweise"
reset_state
run --yes --id=222 --port=9100 --memory=1536
assert_exit 0
assert_calls 1 "pct create 222"
assert_calls 1 "--memory 1536"
assert_calls 1 "pct exec 222 -- env PORT=9100"

# ══════════════════════════ K. Belegte IDs ══════════════════════════════════
t "K1 belegte 200 → automatisch 201"
reset_state
echo "200 running - anderer" > "$STATE/list.txt"
echo "running" > "$STATE/200.status"
run --yes
assert_exit 0
assert_calls 1 "pct create 201"
assert_out "Container 201 erstellt"

t "K2 explizite belegte CT-ID (CT) bricht ab"
reset_state
echo "200 running - anderer" > "$STATE/list.txt"
echo "running" > "$STATE/200.status"
run --yes --id 200
assert_nonzero
assert_out "bereits belegt"
assert_no_calls "pct create"

t "K3 explizite belegte ID (VM via qm) bricht ab"
reset_state
echo "201 testvm stopped 512 8 -" > "$STATE/qm-list.txt"
run --yes --id 201
assert_nonzero
assert_out "bereits belegt"
assert_no_calls "pct create"

# ══════════════════════════ L. DNS-Fallback ═════════════════════════════════
t "L1 DNS gestört → Fallback-Nameserver + Hook"
reset_state
touch "$STATE/dns-broken"
run --yes
assert_exit 0
assert_out "DNS im Container gestört"
assert_out "DNS-Fallback aktiv"
assert_calls 1 "nameserver"
assert_calls 1 "dhclient-enter-hooks"

# ══════════════════════════ M. Fehlerkette ══════════════════════════════════
t "M1 Healthcheck schlägt fehl → vollständige Fehlerkette"
reset_state
touch "$STATE/health_fail"
run --yes
assert_nonzero
assert_out "FEHLER"
assert_out "Exit-Code :"
assert_out "Phase     : Verifikation"
assert_out "CTID      : 200"
assert_out "Web-UI/API antwortet nicht"
assert_out "Container-Diagnose (200)"
assert_out "journalctl -u vereinsradar"

t "M2 Setup-Script schlägt fehl → Fehlerkette mit Phase"
reset_state
touch "$STATE/setup_fail"
run --yes
assert_nonzero
assert_out "FEHLER"
assert_out "Phase     : App-Installation"
assert_out "CTID      : 200"

t "M3 pct create schlägt fehl"
reset_state
touch "$STATE/create_fail"
run --yes
assert_nonzero
assert_out "FEHLER"
assert_out "pct create 200 fehlgeschlagen"

t "M4 Frontend fehlt → Verifikation schlägt fehl"
reset_state
touch "$STATE/no_static"
run --yes
assert_nonzero
assert_out "Frontend-Build fehlt im Container"
assert_out "Phase     : Verifikation"

# ══════════════════════════ N. Debug / non-interaktiv ═══════════════════════
t "N1 --debug liefert bash -x-Trace"
reset_state
run --status --debug
assert_exit 0
assert_oregex '^\+ '

t "N2 --non-interactive entspricht --yes"
reset_state
run --non-interactive
assert_exit 0
assert_out "VereinsRadar ist bereit"

# ══════════════════════════ O. Kombinationen / Fehlerfälle ═════════════════
t "O1 --update + --uninstall kombiniert → Fehler"
reset_state
run --update --uninstall
assert_nonzero
assert_out "nicht kombiniert"

t "O2 --id außerhalb des Bereichs"
reset_state
run --id 42 --yes
assert_nonzero
assert_out "zwischen 100 und 999999999"

t "O3 unbekanntes Positionsargument"
reset_state
run foo --yes
assert_nonzero
assert_out "Unerwartetes Argument"

t "O4 --rootfs ohne Wert"
reset_state
run --rootfs
assert_nonzero
assert_out "braucht einen Wert"

t "O5 Trenner -- vor Optionen (direkt und im README-bash-c-Muster)"
reset_state
run -- --status
assert_exit 0
assert_out "Kein Container mit Hostname"
OUT="$CASE_DIR/out-bashc.log"
set +e
if [[ "$(id -u)" -ne 0 ]] && command -v unshare >/dev/null 2>&1 && unshare -rm true 2>/dev/null; then
  unshare -rm bash -c "$(cat "$INSTALLER")" -- --status >"$OUT" 2>&1 </dev/null
else
  bash -c "$(cat "$INSTALLER")" -- --status >"$OUT" 2>&1 </dev/null
fi
RC=$?
set -e
assert_exit 0
assert_out "Kein Container mit Hostname"

t "O6 README-bash-c-Muster mit Optionen hinter --"
reset_state
OUT="$CASE_DIR/out-bashc-opts.log"
set +e
if [[ "$(id -u)" -ne 0 ]] && command -v unshare >/dev/null 2>&1 && unshare -rm true 2>/dev/null; then
  unshare -rm bash -c "$(cat "$INSTALLER")" -- --rootfs 2 >"$OUT" 2>&1 </dev/null
else
  bash -c "$(cat "$INSTALLER")" -- --rootfs 2 >"$OUT" 2>&1 </dev/null
fi
RC=$?
set -e
assert_nonzero
assert_out "Disk muss mindestens 4 GB"

# ══════════════════════════ Ergebnis ════════════════════════════════════════
echo
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Ergebnis: ${PASS} passed / ${FAIL} failed"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
if (( FAIL > 0 )); then exit 1; fi
