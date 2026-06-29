# Checklist completa Google Ads API (semplice)

Questa guida e fatta per arrivare a:

- `ci sono campagne attive? sì: realizzo il report`
- `ci sono campagne attive? no: non realizzo il report`

Se non ci sono campagne attive, lo script si mette in pausa da solo e ricontrolla dopo 7 giorni.

## 0) Cosa ho gia preparato io
- Script pronto: `monitor_google_ads_api.py`
- Scheduler pronto: `setup_daily_google_ads_4pm.ps1`
- Variabili gia predisposte in `.env.example`

## 1) Cosa devi fare tu (manuale, per forza)
Io qui non posso entrare nel tuo account Google/Cloud al posto tuo. Questi passaggi li fai tu una volta sola.

1. Entra in [Google Ads API Center](https://ads.google.com/aw/apicenter).
2. Copia il `Developer token`.
3. Vai su [Google Cloud Console](https://console.cloud.google.com/).
4. Crea (o usa) un progetto.
5. Abilita API: `Google Ads API`.
6. Configura schermata consenso OAuth.
7. Crea credenziali OAuth "Desktop app".
8. Copia:
   - `Client ID`
   - `Client secret`
9. Genera un `refresh token` OAuth per quell'app.
10. Se usi MCC (account manager), copia anche il `Login Customer ID` (senza trattini).

## 2) Incolla i dati nel file .env
Apri il file `.env` e compila questi campi:

- `GOOGLE_ADS_CUSTOMER_ID=5646113728`
- `GOOGLE_ADS_LOGIN_CUSTOMER_ID=` (solo se MCC)
- `GOOGLE_ADS_DEVELOPER_TOKEN=...`
- `GOOGLE_ADS_OAUTH_CLIENT_ID=...`
- `GOOGLE_ADS_OAUTH_CLIENT_SECRET=...`
- `GOOGLE_ADS_REFRESH_TOKEN=...`

Controlla anche che SMTP sia corretto:
- `SMTP_HOST`
- `SMTP_PORT`
- `SMTP_USERNAME`
- `SMTP_PASSWORD`
- `SMTP_FROM`
- `SMTP_TO=giulia@babinimazzari.com`

## 3) Test immediato (manuale)
Nel progetto, esegui:

1. `python -m pip install -r requirements.txt`
2. `python monitor_google_ads_api.py doctor`
3. `python monitor_google_ads_api.py check --force-email`

Risultato atteso:
- vedi in console `ci sono campagne attive? sì: realizzo il report`
- vedi in console la spesa di oggi
- ricevi email test

Se invece vedi:

- `ci sono campagne attive? no: non realizzo il report`

allora non c'e nessun report da mandare e l'automazione entra in pausa.

Nota: qui per "campagne attive" intendiamo solo quelle davvero in delivery, cioe con `campaign.status = ENABLED` e `campaign.primary_status = ELIGIBLE`.

## 4) Attiva routine giornaliera alle 16:00
Esegui:

`powershell -ExecutionPolicy Bypass -File .\setup_daily_google_ads_4pm.ps1`

Questo crea/aggiorna il task `GoogleAdsDailySpend4PM`.
Il task resta giornaliero, ma quando non ci sono campagne attive lo script smette di generare report e fa solo un controllo settimanale.

## 5) Se qualcosa non va
Messaggi comuni:
- "Variabile mancante": manca un campo nel `.env`.
- "AUTHENTICATION_ERROR": OAuth non valido (client/secret/refresh token).
- "CUSTOMER_NOT_FOUND" o "PERMISSION_DENIED": customer id o permessi sbagliati.
- "DEVELOPER_TOKEN_NOT_APPROVED": token non ancora approvato per prod.

## 6) Sicurezza (importantissimo)
- Non inviare mai `.env` via chat o email.
- Tieni il file `.env` solo sul tuo PC.
- Se una chiave si espone, rigenerala subito.
