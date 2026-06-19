#!/usr/bin/env bash
# Tymczasowy deploy uptime-monitora na K3s (obok scale-app).
#
# Obraz idzie do GHCR (deployer ma dostep do dockera, NIE potrzebuje sudo/roota).
# Czesc kubectl odpalaj tam, gdzie masz kubeconfig do klastra (np. na macu —
# ten sam, ktory wrzuciles do GH secret KUBECONFIG).
#
# Wymagane zmienne:
#   UPTIME_DOMAIN   - domena, np. uptime.twojadomena.pl (A-record musi celowac w VPS)
#   GHCR_PAT        - GitHub Personal Access Token z write:packages (do push) / read:packages (do pull)
#   RESEND_API_KEY  - klucz Resend
#   RESEND_FROM     - adres nadawcy (np. alert@formbit.pl)
#   ALERT_TO        - odbiorca alertow
#
# Opcjonalnie: export KUBECTL="kubectl --kubeconfig=/sciezka/do/kubeconfig"
set -euo pipefail

: "${UPTIME_DOMAIN:?ustaw UPTIME_DOMAIN, np. export UPTIME_DOMAIN=uptime.twojadomena.pl}"
: "${RESEND_API_KEY:?ustaw RESEND_API_KEY}"
: "${RESEND_FROM:=onboarding@resend.dev}"
: "${ALERT_TO:?ustaw ALERT_TO}"

KUBECTL="${KUBECTL:-kubectl}"
IMAGE="ghcr.io/7aku8/uptime-monitor:latest"
HERE="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$HERE/.." && pwd)"

echo "==> 1/5 Build + push obrazu do GHCR ($IMAGE)"
: "${GHCR_PAT:?ustaw GHCR_PAT (token z write:packages)}"
echo "$GHCR_PAT" | docker login ghcr.io -u 7aku8 --password-stdin
docker build --provenance=false -t "$IMAGE" "$PROJECT_ROOT"
docker push "$IMAGE"

echo "==> 2/5 Namespace"
$KUBECTL create namespace uptime-monitor --dry-run=client -o yaml | $KUBECTL apply -f -

echo "==> 3/5 Secret z kluczami Resend"
$KUBECTL -n uptime-monitor create secret generic uptime-secrets \
  --from-literal=RESEND_API_KEY="$RESEND_API_KEY" \
  --from-literal=RESEND_FROM="$RESEND_FROM" \
  --from-literal=ALERT_TO="$ALERT_TO" \
  --dry-run=client -o yaml | $KUBECTL apply -f -

# Jesli pakiet GHCR zostanie PRYWATNY, utworz tez pull-secret i odkomentuj
# imagePullSecrets w uptime-monitor.yaml:
#   $KUBECTL -n uptime-monitor create secret docker-registry ghcr-secret \
#     --docker-server=ghcr.io --docker-username=7aku8 --docker-password="$GHCR_PAT"

echo "==> 4/5 Aplikuje manifesty (domena: $UPTIME_DOMAIN)"
UPTIME_DOMAIN="$UPTIME_DOMAIN" envsubst '${UPTIME_DOMAIN}' < "$HERE/uptime-monitor.yaml" | $KUBECTL apply -f -

echo "==> 5/5 Czekam az web wstanie"
$KUBECTL -n uptime-monitor rollout status deploy/web --timeout=180s || true

echo
echo "Sprawdz:"
echo "  $KUBECTL -n uptime-monitor get pods,ingress,certificate"
echo "Po wystawieniu certu: https://$UPTIME_DOMAIN"