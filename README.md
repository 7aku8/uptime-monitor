# Uptime Monitor

Prosty monitoring dostępności stron WWW. Cyklicznie odpytuje skonfigurowane
adresy (HTTP GET), zapisuje wyniki w Postgresie, pokazuje status page z historią
i uptime, a po przekroczeniu progu błędów wysyła alert mailowy przez Resend.
Projekt zaliczeniowy — całość startuje jednym `docker compose up`.

## Wymagania

- Docker + Docker Compose v2
- (opcjonalnie) konto [Resend](https://resend.com) z API key — free tier w zupełności wystarcza.
  Bez klucza aplikacja działa normalnie, tylko zamiast maila loguje warning.

## Uruchomienie

```bash
cp .env.example .env
# uzupełnij RESEND_API_KEY i ALERT_TO (opcjonalnie)
# edytuj listę monitorowanych adresów w targets.yml
docker compose up -d
```

Status page: <http://localhost:8080>
Health check: <http://localhost:8080/healthz>
JSON API: <http://localhost:8080/api/status>

## Resend setup

1. Załóż konto na <https://resend.com> i wejdź w **API Keys → Create API Key**.
2. Skopiuj klucz (`re_...`) do `.env` jako `RESEND_API_KEY`.
3. Ustaw `ALERT_TO` na adres, na który mają lecieć alerty.
4. **From:** do testów wystarczy domyślny `onboarding@resend.dev` (działa bez własnej
   domeny). Produkcyjnie zweryfikuj własną domenę w Resend i ustaw np.
   `RESEND_FROM=alerts@twojadomena.pl`.

Bez `RESEND_API_KEY` aplikacja nie wysyła maili — w logach pojawi się
`RESEND_API_KEY nie ustawione — pomijam wysyłkę maila`.

## Dodawanie targetu

Edytuj `targets.yml`:

```yaml
targets:
  - name: Moja strona
    url: https://example.com
    check_interval_s: 60   # co ile sekund sprawdzać (domyślnie 60)
    fail_threshold: 2      # ile kolejnych błędów -> incydent (domyślnie 2)
    timeout_s: 10          # timeout requestu (domyślnie 10)
```

Po zmianie pliku przeładuj aplikację:

```bash
docker compose restart app
```

Targety są synchronizowane po polu `name`. Usunięcie targetu z pliku **nie** kasuje
historii — rekord jest jedynie dezaktywowany (`enabled = false`).

## Jak działają alerty

- Target uznawany jest za **down**, gdy odpowiedź ma status `>= 400` (4xx/5xx) albo
  request się nie powiedzie (timeout, connection error).
- Pojedynczy błąd **nie** generuje alertu — dopiero `fail_threshold` kolejnych błędów
  pod rząd otwiera incydent i wysyła mail `[DOWN]`. Dzięki temu chwilowe
  mignięcia sieci nie spamują skrzynki.
- Gdy target wraca do życia, incydent jest zamykany i leci mail `[UP] ... recovered`
  z czasem trwania awarii i liczbą prób.

## UI preview

> _(screenshot placeholder — wstaw zrzut ekranu strony `/` po uruchomieniu)_

Status page pokazuje dla każdego targetu kolorowy wskaźnik UP/DOWN, uptime za
24h/7d/30d oraz pasek 90 ostatnich checków (zielony/czerwony, z tooltipem). Strona
odświeża się automatycznie co 30 s. Widok `/target/{id}` pokazuje 500 ostatnich
checków i pełną listę incydentów.

## Architektura

Aplikacja FastAPI w jednym kontenerze, baza Postgres w drugim. Na starcie
(`lifespan`) aplikacja otwiera pulę połączeń psycopg, aplikuje migracje SQL
(własny mechanizm `schema_migrations`, idempotentny) i synchronizuje targety z
`targets.yml` do bazy. APScheduler (`AsyncIOScheduler`) tworzy jeden job per
target z interwałem z konfiguracji; każdy job robi async HTTP GET przez httpx,
zapisuje wynik i w jednej transakcji obsługuje przejścia stanu (UP/DOWN,
otwieranie/zamykanie incydentów). Mail przez Resend HTTP API wysyłany jest dopiero
po commicie, żeby błąd API nie blokował zapisu danych. Warstwa widoku to czyste
szablony Jinja2 + jeden plik CSS, bez żadnego frontendowego frameworka.
