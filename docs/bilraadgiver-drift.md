# Bilrådgiver – sådan kommer appen online

Målet er en offentlig adresse (fx `https://bilraadgiver.dk`), så betalingstesten kan køre (se [bilraadgiver-betalingstest.md](bilraadgiver-betalingstest.md)).

## Anbefalet opsætning: én lille server med Docker og Caddy

En virtuel server med 1 CPU og 1 GB RAM er rigeligt (ca. 40–80 kr./md. hos de fleste udbydere). Vælg en udbyder med datacenter i EU.

```
/srv/bilraadgiver/
├── compose.yml
├── Caddyfile
└── data/            # database, evt. annoncer.csv og partnere.json
```

`compose.yml`:

```yaml
services:
  app:
    build:
      context: /sti/til/EV-charging
      dockerfile: Dockerfile.bilraadgiver
    restart: unless-stopped
    command: ["python", "-m", "bilraadgiver", "--host", "0.0.0.0", "--bag-proxy",
              "--partnere", "/data/partnere.json"]       # fjern --partnere, hvis der ingen er
    environment:
      ANTHROPIC_API_KEY: ${ANTHROPIC_API_KEY}           # læses fra .env – læg ALDRIG nøglen i git
      # BILRAADGIVER_OPSLAG_URL: https://api.leverandoer.dk/v1/koeretoej/{plade}
      # BILRAADGIVER_OPSLAG_NOEGLE: ${OPSLAG_NOEGLE}
    volumes: ["./data:/data"]
  caddy:
    image: caddy:2
    restart: unless-stopped
    ports: ["80:80", "443:443"]
    volumes: ["./Caddyfile:/etc/caddy/Caddyfile", "caddy:/data"]
volumes:
  caddy:
```

`Caddyfile` (Caddy henter selv et gratis HTTPS-certifikat):

```
bilraadgiver.dk {
    reverse_proxy app:8090
}
```

Start med `docker compose up -d`. Med rigtige prisdata tilføjes `"--data", "/data/annoncer.csv"` til `command`.

`--bag-proxy` betyder, at appen læser brugerens IP fra `X-Forwarded-For`. Det er nødvendigt for loftet over AI-kald pr. bruger. Brug kun flaget, når appen står bag Caddy eller en anden proxy, ellers kan loftet omgås.

## Indstillinger

| | Betydning |
|---|---|
| `ANTHROPIC_API_KEY` | Nøgle til Claude (AI-rådgiveren). Uden nøgle virker alt andet, og rådet bliver regelbaseret. |
| `BILRAADGIVER_AI=0` | Slå AI helt fra |
| `BILRAADGIVER_AI_MODEL` | Anden Claude-model (standard: `claude-opus-5-5`) |
| `BILRAADGIVER_OPSLAG_URL` / `_NOEGLE` | Dataleverandør til nummerpladeopslag. Uden dem bruges demo-plader (DEMO01–DEMO05). |
| `--ai-pr-time` / `--ai-pr-dag` | Loft over AI-kald og opslag pr. bruger pr. time (standard 30) og i alt pr. døgn (standard 2.000) |
| `--data FIL` | Rigtige annoncer/handler (CSV) |
| `--brug-handler` | Træn også på de købspriser, brugerne har indsendt |
| `--partnere FIL` | Partnere (se `docs/partnere.eksempel.json`) |

## Omkostninger at holde øje med

- **Claude:** ca. 0,3–0,5 kr. pr. råd og ca. 0,2 kr. pr. udfyldt annonce **(skøn – mål det med evalueringen)**. Med standardloftet på 2.000 kald i døgnet er den værste dag ca. 1.000 kr. Sæt også en månedlig grænse for forbruget i Claude Console.
- **Nummerpladeopslag:** afhænger af leverandøren. Opslag gemmes et døgn, så den samme bil kun koster én gang.

## Daglig drift

```bash
docker compose exec app python -m bilraadgiver --statistik            # tragten for de sidste 30 dage
docker compose exec app python -m bilraadgiver --eksporter-handler /data/handler.csv
cp data/bilraadgiver.db backup/bilraadgiver-$(date +%F).db            # backup (kan køres fra cron)
```

Sletning af en e-mail fra ventelisten (fx efter anmodning):

```bash
docker compose exec app python -c "from bilraadgiver.db import DB; DB('/data/bilraadgiver.db').slet_email('navn@eksempel.dk')"
```

## Før lancering – tjekliste

- [ ] Vilkår og privatlivspolitik er udfyldt (firmanavn, CVR, kontakt) og gennemgået af en advokat
- [ ] Databehandleraftale med Anthropic, hosting og evt. dataleverandør
- [ ] `ANTHROPIC_API_KEY` ligger i `.env` på serveren, ikke i git, og der er sat en forbrugsgrænse
- [ ] Evalueringen er kørt mod Claude (`python -m bilraadgiver.evaluering --koer`), og resultatet er læst
- [ ] Demo-banneret står stadig på, hvis der ikke er rigtige prisdata
- [ ] Backup af `data/` kører
