# Shopify App Ads Email Alert (Partner Dashboard)

Questo progetto controlla la spesa giornaliera delle Shopify App Store Ads dalla Partner Dashboard e invia un'email quando supera la soglia (default: 20 EUR).

## Importante su accesso
Non devi dare accesso diretto a me come persona/account esterno.
Il monitor gira sul tuo computer usando una sessione login salvata localmente.

## 1) Installazione
1. Installa dipendenze Python:

```bash
pip install -r requirements.txt
```

2. Installa browser runtime di Playwright:

```bash
python -m playwright install chromium
```

## 2) Configurazione
1. Copia `.env.example` in `.env`.
2. Aggiorna almeno:
- `PARTNER_ADS_URL` (tuo URL ads partner)
- parametri SMTP
- `ALERT_THRESHOLD_EUR=20`

## 3) Accesso alla Partner Dashboard (una volta sola)
Esegui:

```bash
python monitor_partner_ads.py auth
```

Si apre il browser:
1. fai login nel Partner Dashboard,
2. apri la pagina ads,
3. torna al terminale e premi INVIO.

Questo salva la sessione in `state/partner_auth_state.json`.

## 4) Test controllo manuale
Esegui:

```bash
python monitor_partner_ads.py check
```

- legge la spesa giornaliera dalla pagina ads,
- se supera soglia invia email,
- salva stato in `state/partner_ads_state.json`.

## 5) Schedulazione locale ogni giorno alle 11:00
Esegui PowerShell:

```powershell
.\setup_daily_check_11am.ps1
```

Crea/aggiorna il task `ShopifyPartnerAdsDailyCheck11AM`.

## 6) PC spento
Se il PC è spento alle 11:00, il check non gira.
Per girare sempre serve un server/cloud sempre acceso.
