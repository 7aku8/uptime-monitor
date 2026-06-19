# Cofnięcie tymczasowego deployu uptime-monitora

Kolejność dowolna, ale 1) to jedyny krok który realnie "gasi" apkę.
Nic z poniższego nie dotyka scale-app ani współdzielonego cert-managera/ClusterIssuera.

## 1. Klaster — usuń namespace (z maca, Twój kubeconfig)
```bash
kubectl delete namespace uptime-monitor
```
Kasuje: web, db (emptyDir → dane znikają), flaky, ConfigMapy, secret `uptime-secrets`,
Ingress, Certificate i `uptime-tls-secret`. Sprawdź: `kubectl get ns uptime-monitor` → `NotFound`.

(Skrót: `./k8s-temp/teardown.sh`)

## 2. GHCR — usuń pakiet z obrazem
GitHub → profil → Packages → `uptime-monitor` → Package settings → **Delete package**.

## 3. VPS — obrazy i login do dockera (jako deployer)
```bash
docker rmi ghcr.io/7aku8/uptime-monitor:latest uptime-monitor:local
docker image prune -f          # opcjonalnie: warstwy bazowe/cache
docker logout ghcr.io          # opcjonalnie: usuwa ~/.docker creds do GHCR
rm -rf /opt/uptime-monitor     # kopia projektu wgrana rsynciem
```

## 4. DNS — usuń A-record
Skasuj rekord `uptime.twojadomena.pl` u rejestratora/DNS.

## 5. Lokalnie (mac) — pliki pomocnicze
```bash
rm -rf /Users/7akub/Private/Studies/uptime-monitor/k8s-temp
```

## Czego NIE ruszać
- ClusterIssuer `letsencrypt-prod`, cert-manager, Traefik — współdzielone ze scale-app.
- Namespace `scale-app` i `monitoring`.
- Sekret Resend nigdy nie był w plikach (tylko w k8s Secret) — znika z pkt. 1.