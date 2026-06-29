import argparse
import json
import os
import smtplib
from dataclasses import dataclass
from datetime import date, datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from email.message import EmailMessage
from pathlib import Path

from dotenv import load_dotenv


@dataclass
class Config:
    customer_id: str
    developer_token: str
    oauth_client_id: str
    oauth_client_secret: str
    oauth_refresh_token: str
    login_customer_id: str
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_from: str
    smtp_to: str
    smtp_use_tls: bool
    state_file: Path


def parse_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def required_env(name: str) -> str:
    value = os.getenv(name, "").strip()
    if not value:
        raise RuntimeError(f"Variabile mancante: {name}")
    return value


def load_config() -> Config:
    load_dotenv()
    return Config(
        customer_id=required_env("GOOGLE_ADS_CUSTOMER_ID").replace("-", ""),
        developer_token=required_env("GOOGLE_ADS_DEVELOPER_TOKEN"),
        oauth_client_id=required_env("GOOGLE_ADS_OAUTH_CLIENT_ID"),
        oauth_client_secret=required_env("GOOGLE_ADS_OAUTH_CLIENT_SECRET"),
        oauth_refresh_token=required_env("GOOGLE_ADS_REFRESH_TOKEN"),
        login_customer_id=os.getenv("GOOGLE_ADS_LOGIN_CUSTOMER_ID", "").replace("-", "").strip(),
        smtp_host=required_env("SMTP_HOST"),
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_username=required_env("SMTP_USERNAME"),
        smtp_password=required_env("SMTP_PASSWORD"),
        smtp_from=required_env("SMTP_FROM"),
        smtp_to=required_env("SMTP_TO"),
        smtp_use_tls=parse_bool(os.getenv("SMTP_USE_TLS", "true"), True),
        state_file=Path(os.getenv("GOOGLE_ADS_STATE_FILE", "state/google_ads_state.json")),
    )


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def write_json(path: Path, data: dict) -> None:
    ensure_parent(path)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def read_json(path: Path, default_value: dict) -> dict:
    if not path.exists():
        return default_value
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def make_client(config: Config):
    from google.ads.googleads.client import GoogleAdsClient

    payload = {
        "developer_token": config.developer_token,
        "client_id": config.oauth_client_id,
        "client_secret": config.oauth_client_secret,
        "refresh_token": config.oauth_refresh_token,
        "use_proto_plus": True,
    }
    if config.login_customer_id:
        payload["login_customer_id"] = config.login_customer_id

    return GoogleAdsClient.load_from_dict(payload)


def fetch_today_spend(customer_id: str, client) -> tuple[Decimal, str, str]:
    ga_service = client.get_service("GoogleAdsService")
    query = """
        SELECT
          customer.currency_code,
          metrics.cost_micros,
          segments.date
        FROM customer
        WHERE segments.date = CURRENT_DATE
    """

    response = ga_service.search(customer_id=customer_id, query=query)

    total_micros = 0
    currency = ""
    day = date.today().isoformat()
    for row in response:
        total_micros += int(row.metrics.cost_micros or 0)
        currency = row.customer.currency_code or currency
        day = str(row.segments.date or day)

    amount = (Decimal(total_micros) / Decimal(1_000_000)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if not currency:
        currency = "N/A"

    return amount, currency, day


def fetch_active_campaigns(customer_id: str, client) -> list[str]:
    ga_service = client.get_service("GoogleAdsService")
    query = """
        SELECT
          campaign.id,
          campaign.name,
          campaign.status,
          campaign.primary_status
        FROM campaign
        WHERE campaign.status = ENABLED
          AND campaign.primary_status = ELIGIBLE
        LIMIT 10
    """

    response = ga_service.search(customer_id=customer_id, query=query)
    names = []
    for row in response:
        if row.campaign.name:
            names.append(row.campaign.name)
    return names


def send_email(config: Config, subject: str, body: str) -> None:
    message = EmailMessage()
    message["Subject"] = subject
    message["From"] = config.smtp_from
    message["To"] = config.smtp_to
    message.set_content(body)

    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=30) as server:
        if config.smtp_use_tls:
            server.starttls()
        server.login(config.smtp_username, config.smtp_password)
        server.send_message(message)


def format_status_names(names: list[str]) -> str:
    if not names:
        return "nessuna"
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return f"{names[0]} e {names[1]}"
    return ", ".join(names[:3]) + ("..." if len(names) > 3 else "")


def should_probe_campaigns(state: dict, today: date) -> bool:
    mode = state.get("mode", "active")
    if mode != "paused":
        return True

    last_probe = state.get("last_campaign_probe_date")
    if not last_probe:
        return True

    try:
        last_probe_date = date.fromisoformat(last_probe)
    except ValueError:
        return True

    return (today - last_probe_date).days >= 7


def run_doctor() -> int:
    load_dotenv()
    required = [
        "GOOGLE_ADS_CUSTOMER_ID",
        "GOOGLE_ADS_DEVELOPER_TOKEN",
        "GOOGLE_ADS_OAUTH_CLIENT_ID",
        "GOOGLE_ADS_OAUTH_CLIENT_SECRET",
        "GOOGLE_ADS_REFRESH_TOKEN",
        "SMTP_HOST",
        "SMTP_PORT",
        "SMTP_USERNAME",
        "SMTP_PASSWORD",
        "SMTP_FROM",
        "SMTP_TO",
    ]
    missing = [name for name in required if not os.getenv(name, "").strip()]
    if missing:
        print("Mancano queste variabili nel file .env:")
        for name in missing:
            print(f"- {name}")
        return 2

    print("OK: file .env completo.")
    return 0


def run_check(force_email: bool = False) -> int:
    config = load_config()
    client = make_client(config)
    state = read_json(config.state_file, default_value={})
    today = date.today()

    if not should_probe_campaigns(state, today):
        print("ci sono campagne attive? no: non realizzo il report")
        print("Modalita pausa attiva: prossimo controllo tra una settimana.")
        return 0

    active_campaigns = fetch_active_campaigns(config.customer_id, client)
    now_utc = datetime.now(timezone.utc).isoformat()
    state["last_campaign_probe_utc"] = now_utc
    state["last_campaign_probe_date"] = today.isoformat()
    state["active_campaign_count"] = len(active_campaigns)
    state["active_campaign_names"] = active_campaigns[:10]

    if not active_campaigns:
        print("ci sono campagne attive? no: non realizzo il report")
        if state.get("mode") != "paused":
            state["mode"] = "paused"
            state["paused_at_utc"] = now_utc
            state["pause_notified_utc"] = now_utc
            write_json(config.state_file, state)

            subject = "[Google Ads] Nessuna campagna attiva - report sospeso"
            body = "\n".join(
                [
                    "Non ci sono campagne attive su Google Ads, quindi il report giornaliero non viene generato.",
                    "",
                    f"Account: {config.customer_id}",
                    f"Data controllo: {today.isoformat()}",
                    "",
                    "L'automazione resta in pausa e ricontrollera automaticamente tra una settimana.",
                ]
            )
            send_email(config, subject, body)
            print("Email di pausa inviata.")
        else:
            write_json(config.state_file, state)
            print("Modalita pausa gia attiva: nessun report inviato.")
        return 0

    if state.get("mode") == "paused":
        state["mode"] = "active"
        state["resumed_at_utc"] = now_utc

    amount, currency, day = fetch_today_spend(config.customer_id, client)
    state["last_check_utc"] = now_utc
    state["account"] = config.customer_id
    state["date"] = day
    state["amount"] = str(amount)
    state["currency"] = currency
    state["mode"] = "active"
    write_json(config.state_file, state)

    print("ci sono campagne attive? sì: realizzo il report")
    print(f"Spesa Google Ads ({day}): {amount} {currency}")

    subject = f"Spesa Google Ads {day}: {amount} {currency}"
    if force_email:
        subject = f"[TEST] {subject}"

    body = "\n".join(
        [
            "Report spesa Google Ads.",
            "",
            f"Data: {day}",
            f"Account: {config.customer_id}",
            f"Spesa: {amount} {currency}",
            f"Campagne attive: {len(active_campaigns)}",
            f"Campagne: {format_status_names(active_campaigns)}",
            "",
            "Messaggio automatico.",
        ]
    )
    send_email(config, subject, body)
    print("Email inviata.")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Google Ads daily spend monitor (API)")
    parser.add_argument("command", choices=["doctor", "check"], help="doctor: controlla setup, check: legge spesa e invia email")
    parser.add_argument("--force-email", action="store_true", help="Usa subject di test (solo check).")
    args = parser.parse_args()

    if args.command == "doctor":
        return run_doctor()

    if args.command == "check":
        return run_check(force_email=args.force_email)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
