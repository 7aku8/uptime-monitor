#!/usr/bin/env bash
# Cofa tymczasowy deploy uptime-monitora. NIE rusza scale-app ani wspoldzielonego
# cert-managera / ClusterIssuera letsencrypt-prod.
#
# Czesc kubectl odpalaj z maca (Twoj kubeconfig). Czesc docker — na VPS jako deployer.
set -euo pipefail
KUBECTL="${KUBECTL:-kubectl}"

echo "==> Kasuje caly namespace uptime-monitor (deploymenty, baza, configi, secret, ingress, cert+tls)"
$KUBECTL delete namespace uptime-monitor --ignore-not-found

echo
echo "Sprawdz, ze zniknal:"
echo "  $KUBECTL get ns uptime-monitor   # powinno byc 'NotFound'"
echo
echo "Reszta recznie (patrz TEARDOWN.md): obraz GHCR, obrazy/login docker na VPS, DNS, pliki lokalne."