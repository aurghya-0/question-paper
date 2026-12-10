#!/usr/bin/env bash
# One-command deploy for a Debian 12+ / Ubuntu 22.04+ server.
#
#   git clone https://github.com/aurghya-0/question-paper.git
#   cd question-paper
#   sudo ./deploy.sh
#
# First run: installs Docker (and Caddy for HTTPS if you give a domain), asks for your Anthropic API key and domain,
# writes .env, builds the image, starts the app and creates the first admin account (mobile number + password).
# Later runs: pull the latest code, rebuild and restart, keeping .env and generated papers.
#
# Non-interactive (e.g. from CI):
#   sudo DOMAIN=paper.example.com ANTHROPIC_API_KEY=sk-ant-... ADMIN_MOBILE=98XXXXXXXX ADMIN_NAME='Head Master' \n#        ADMIN_PASSWORD='...' ./deploy.sh

set -euo pipefail

APP=question-paper
PORT=8000
VOLUME=qp-output
DATA_VOLUME=qp-data   # accounts database: back this volume up
DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ENV_FILE="$DIR/.env"

say()  { printf '\n\033[1;34m==>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33mWarning:\033[0m %s\n' "$*" >&2; }
die()  { printf '\033[1;31mError:\033[0m %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run it with sudo:  sudo ./deploy.sh"
command -v apt-get >/dev/null || die "this script supports Debian/Ubuntu (apt) servers only"
[[ -f "$DIR/Dockerfile" ]] || die "run it from the question-paper folder (Dockerfile not found)"
INTERACTIVE=0; [[ -t 0 ]] && INTERACTIVE=1

# ---------- .env helpers ----------

get_env() {  # value of KEY in .env (empty if missing)
  [[ -f "$ENV_FILE" ]] || return 0
  grep -E "^$1=" "$ENV_FILE" | tail -n 1 | cut -d= -f2- || true
}

set_env() {  # replace or add KEY=VALUE without touching other lines
  local key=$1 value=$2 tmp
  tmp="$(mktemp)"
  [[ -f "$ENV_FILE" ]] && awk -v k="$key" 'index($0, k "=") != 1' "$ENV_FILE" > "$tmp"
  printf '%s=%s\n' "$key" "$value" >> "$tmp"
  mv "$tmp" "$ENV_FILE"
}

ask() {  # ask VAR "prompt" [secret]: env var wins, then existing .env value, then a prompt
  local var=$1 prompt=$2 secret=${3:-} current
  current="${!var:-$(get_env "$var")}"
  if [[ -z "$current" && $INTERACTIVE -eq 1 ]]; then
    if [[ -n "$secret" ]]; then read -rsp "$prompt" current; echo; else read -rp "$prompt" current; fi
  fi
  printf -v "$var" '%s' "$current"
}

# ---------- 1. packages ----------

say "Installing Docker, git and curl (only what is missing)"
export DEBIAN_FRONTEND=noninteractive
need=()
command -v docker >/dev/null || need+=(docker.io)
command -v git    >/dev/null || need+=(git)
command -v curl   >/dev/null || need+=(curl)
if ((${#need[@]})); then
  apt-get update -qq
  apt-get install -y -qq "${need[@]}"
fi
systemctl enable --now docker >/dev/null 2>&1 || true
docker info >/dev/null 2>&1 || die "Docker is installed but not running (try: systemctl status docker)"

# ---------- 2. code ----------

if [[ -d "$DIR/.git" ]]; then
  say "Updating the code"
  git -c safe.directory="$DIR" -C "$DIR" pull --ff-only \
    || warn "git pull failed (local changes?); deploying the code as it is"
fi

# ---------- 3. settings (.env) ----------

say "Settings"
if [[ ! -f "$ENV_FILE" ]]; then
  cp "$DIR/.env.example" "$ENV_FILE"
  echo "Created .env from .env.example"
fi

ask ANTHROPIC_API_KEY "Anthropic API key (input hidden): " secret
[[ -n "$ANTHROPIC_API_KEY" ]] || die "ANTHROPIC_API_KEY is required (set it in $ENV_FILE or pass it as an env var)"
set_env ANTHROPIC_API_KEY "$ANTHROPIC_API_KEY"

DOMAIN="${DOMAIN:-$(get_env DEPLOY_DOMAIN)}"
if [[ -z "$DOMAIN" && $INTERACTIVE -eq 1 && -z "$(get_env DEPLOY_DOMAIN_ASKED)" ]]; then
  read -rp "Domain name pointing to this server, for HTTPS (leave empty to skip): " DOMAIN
  set_env DEPLOY_DOMAIN_ASKED 1
fi
set_env DEPLOY_DOMAIN "$DOMAIN"

if [[ "$(get_env AUTH_REQUIRED)" == "false" ]]; then
  warn "AUTH_REQUIRED=false in $ENV_FILE: sign-in is OFF and anyone can generate papers on your API key."
fi

if [[ -z "$(get_env SECRET_KEY)" ]]; then
  set_env SECRET_KEY "$(head -c 48 /dev/urandom | base64 | tr -d '/+=\n')"
  echo "Generated SECRET_KEY"
fi
chmod 600 "$ENV_FILE"

# ---------- 4. build ----------

# Small VPSs (512 MB-1 GB RAM, no swap) run out of memory while pip installs packages during the build
# ("Killed", exit code 137). Add a 2 GB swap file once; it stays across reboots and costs only disk space.
mem_mb=$(awk '/^MemTotal/ {print int($2 / 1024)}' /proc/meminfo)
swap_mb=$(awk '/^SwapTotal/ {print int($2 / 1024)}' /proc/meminfo)
if (( mem_mb < 2000 && swap_mb < 1000 )); then
  say "This server has ${mem_mb} MB RAM and no swap: adding a 2 GB swap file so the build doesn't run out of memory"
  if [[ ! -f /swapfile ]]; then
    fallocate -l 2G /swapfile 2>/dev/null || dd if=/dev/zero of=/swapfile bs=1M count=2048 status=none
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
  fi
  swapon /swapfile 2>/dev/null || true
  grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >> /etc/fstab
  awk '/^SwapTotal/ {printf "Swap now: %d MB\n", $2 / 1024}' /proc/meminfo
fi

say "Building the image (first build takes a few minutes)"
docker build -t "$APP:latest" "$DIR"

# ---------- 4b. restore the database on a fresh server ----------

# Accounts and the paper list are backed up to R2 (app/backup.py). On a new or rebuilt server the database volume
# is empty: bring the newest backup back before the app starts, so nothing is lost.
if [[ -n "$(get_env R2_BUCKET)" ]]; then
  oneoff=(docker run --rm --env-file "$ENV_FILE" -v "$DATA_VOLUME:/app/data" "$APP:latest")
  if ! "${oneoff[@]}" python -m app.manage has-database 2>/dev/null; then
    if "${oneoff[@]}" python -m app.manage list-backups 2>/dev/null | grep -q '\.db\.gz$'; then
      say "Empty database on this server: restoring the newest backup from R2"
      "${oneoff[@]}" python -m app.manage restore-backup || die "restoring the backup failed (see above)"
    else
      echo "No database backups in R2 yet: starting with an empty database."
    fi
  fi
fi

# ---------- 5. run ----------

say "Starting the app"
docker rm -f "$APP" >/dev/null 2>&1 || true
run_args=(-d --name "$APP" --restart unless-stopped --env-file "$ENV_FILE"
          -v "$VOLUME:/app/output" -v "$DATA_VOLUME:/app/data")
if [[ -n "$DOMAIN" ]]; then
  # Behind Caddy on this host: share the host network, listen on localhost only, trust Caddy's forwarded IPs.
  docker run "${run_args[@]}" --network host -e FORWARDED_ALLOW_IPS=127.0.0.1 "$APP:latest" \
    uvicorn app.main:app --host 127.0.0.1 --port "$PORT" --proxy-headers --workers 1
else
  docker run "${run_args[@]}" -p "$PORT:$PORT" "$APP:latest"
fi

printf 'Waiting for the app'
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1; then echo " ok"; break; fi
  printf '.'; sleep 2
done
curl -fsS "http://127.0.0.1:$PORT/healthz" >/dev/null 2>&1 \
  || die "the app did not start; see: docker logs $APP"

# ---------- 5b. first admin account ----------

if [[ "$(get_env AUTH_REQUIRED)" != "false" ]] && ! docker exec "$APP" python -m app.manage has-admin; then
  say "Creating the first admin account (log in with a mobile number and password)"
  ADMIN_MOBILE="${ADMIN_MOBILE:-}"; ADMIN_NAME="${ADMIN_NAME:-}"; ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
  if [[ $INTERACTIVE -eq 1 ]]; then
    [[ -n "$ADMIN_MOBILE" ]] || read -rp "Admin's mobile number: " ADMIN_MOBILE
    [[ -n "$ADMIN_NAME" ]] || read -rp "Admin's name: " ADMIN_NAME
    while [[ -z "$ADMIN_PASSWORD" ]]; do
      read -rsp "Admin password (8+ characters, hidden): " p1; echo
      read -rsp "Repeat the password: " p2; echo
      if [[ "$p1" == "$p2" && ${#p1} -ge 8 ]]; then ADMIN_PASSWORD="$p1"; else warn "Passwords differ or are too short; try again."; fi
    done
  fi
  if [[ -n "$ADMIN_MOBILE" && -n "$ADMIN_PASSWORD" ]]; then
    # Password goes through stdin, so it never appears in the process list.
    printf '%s\n' "$ADMIN_PASSWORD" | docker exec -i "$APP" \
      python -m app.manage create-admin --mobile "$ADMIN_MOBILE" --name "${ADMIN_NAME:-Admin}" \
      || die "could not create the admin account (check the mobile number and password)"
    unset ADMIN_PASSWORD p1 p2
  else
    warn "No admin account yet. Create one with:"
    warn "  sudo docker exec -it $APP python -m app.manage create-admin --mobile 98XXXXXXXX --name \"Your Name\""
  fi
fi

# ---------- 6. HTTPS with Caddy ----------

if [[ -n "$DOMAIN" ]]; then
  say "Setting up HTTPS for $DOMAIN with Caddy"
  if ! command -v caddy >/dev/null; then
    apt-get update -qq
    if apt-cache policy caddy 2>/dev/null | grep -q 'Candidate: [0-9]'; then
      apt-get install -y -qq caddy
    else
      # Older releases (e.g. Ubuntu 22.04) don't package Caddy: use Caddy's official apt repository.
      apt-get install -y -qq debian-keyring debian-archive-keyring apt-transport-https gnupg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
        | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
      curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
        > /etc/apt/sources.list.d/caddy-stable.list
      apt-get update -qq
      apt-get install -y -qq caddy
    fi
  fi

  site="/etc/caddy/$APP.caddy"
  cat > "$site" <<EOF
$DOMAIN {
	encode gzip
	reverse_proxy 127.0.0.1:$PORT
}
EOF
  main=/etc/caddy/Caddyfile
  if [[ ! -f "$main" ]] || grep -q 'root \* /usr/share/caddy' "$main"; then
    # Stock Caddyfile (or none): replace it, keeping a backup.
    [[ -f "$main" ]] && cp "$main" "$main.bak.$(date +%s)"
    printf 'import %s\n' "$site" > "$main"
  elif ! grep -qF "import $site" "$main"; then
    printf '\nimport %s\n' "$site" >> "$main"   # existing custom Caddyfile: add our site to it
  fi
  caddy validate --config "$main" --adapter caddyfile >/dev/null || die "Caddy config is invalid; see $main"
  systemctl enable --now caddy >/dev/null 2>&1 || true
  systemctl reload caddy

  dns_ip="$(getent ahostsv4 "$DOMAIN" 2>/dev/null | awk 'NR==1 {print $1}' || true)"
  if [[ -z "$dns_ip" ]]; then
    warn "$DOMAIN does not resolve yet. Point its A record at this server's public IP;"
    warn "Caddy gets the HTTPS certificate automatically once it does."
  elif ! hostname -I 2>/dev/null | tr ' ' '\n' | grep -qxF "$dns_ip"; then
    echo "Note: $DOMAIN points to $dns_ip. If that is not this server's public IP, HTTPS will not work yet."
  fi
fi

# ---------- 7. firewall ----------

if command -v ufw >/dev/null && ufw status 2>/dev/null | grep -q 'Status: active'; then
  say "Opening the firewall"
  if [[ -n "$DOMAIN" ]]; then ufw allow 80/tcp >/dev/null; ufw allow 443/tcp >/dev/null
  else ufw allow "$PORT/tcp" >/dev/null; fi
fi

# ---------- done ----------

if [[ -n "$DOMAIN" ]]; then
  url="https://$DOMAIN"
else
  url="http://$(hostname -I 2>/dev/null | awk '{print $1}'):$PORT"
  warn "No domain: the site runs over plain HTTP. Give a domain on a later run to get HTTPS."
fi
say "Done. Open $url"
cat <<EOF

  Add or remove teachers:  sign in as admin and open "শিক্ষক পরিচালনা" on the site
  Admin forgot password:   sudo docker exec $APP python -m app.manage reset-password --mobile 98XXXXXXXX
  Update to the latest code:                                       sudo ./deploy.sh
  App logs:                docker logs -f $APP
  Generated papers:        Docker volume '$VOLUME' (deleted after JOB_TTL_HOURS, default 24)
  Accounts database:       Docker volume '$DATA_VOLUME', backed up to R2 automatically (python -m app.manage list-backups)
EOF
