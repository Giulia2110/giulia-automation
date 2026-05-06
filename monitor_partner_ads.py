import argparse
import json
import os
import re
import smtplib
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from pathlib import Path
from typing import Optional

from dotenv import load_dotenv
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
from playwright.sync_api import sync_playwright


@dataclass
class Config:
    partner_ads_url: str
    threshold_eur: Decimal
    smtp_host: str
    smtp_port: int
    smtp_username: str
    smtp_password: str
    smtp_from: str
    smtp_to: str
    smtp_use_tls: bool
    state_file: Path
    storage_state_file: Path


def parse_bool(value: str, default: bool = False) -> bool:
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


def load_config() -> Config:
    load_dotenv()
    return Config(
        partner_ads_url=os.environ["PARTNER_ADS_URL"],
        threshold_eur=Decimal(os.getenv("ALERT_THRESHOLD_EUR", "20")),
        smtp_host=os.environ["SMTP_HOST"],
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_username=os.environ["SMTP_USERNAME"],
        smtp_password=os.environ["SMTP_PASSWORD"],
        smtp_from=os.environ["SMTP_FROM"],
        smtp_to=os.environ["SMTP_TO"],
        smtp_use_tls=parse_bool(os.getenv("SMTP_USE_TLS", "true"), True),
        state_file=Path(os.getenv("STATE_FILE", "state/partner_ads_state.json")),
        storage_state_file=Path(os.getenv("STORAGE_STATE_FILE", "state/partner_auth_state.json")),
    )


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def read_json(path: Path, default_value: dict) -> dict:
    if not path.exists():
        return default_value
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def write_json(path: Path, data: dict) -> None:
    ensure_parent(path)
    with path.open("w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)


def parse_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        return Decimal("0")


def normalize_money(raw: str) -> Optional[Decimal]:
    # Examples handled: "€23.50", "EUR 23,50", "23,50 €", "$25.10"
    match = re.search(r"([-+]?\d{1,3}(?:[.,]\d{3})*(?:[.,]\d{1,2})|[-+]?\d+(?:[.,]\d{1,2})?)", raw)
    if not match:
        return None

    text = match.group(1)
    if "," in text and "." in text:
        if text.rfind(",") > text.rfind("."):
            text = text.replace(".", "").replace(",", ".")
        else:
            text = text.replace(",", "")
    else:
        text = text.replace(",", ".")

    return parse_decimal(text)


def extract_daily_spend_eur(page, debug_dir: Path) -> Decimal:
    # Try known labels first.
    candidate_labels = [
        "today",
        "oggi",
        "daily spend",
        "spesa giornaliera",
        "spend today",
        "cost today",
    ]

    full_text = page.inner_text("body")
    ensure_parent(debug_dir / "placeholder.txt")
    (debug_dir / "last_ads_page_text.txt").write_text(full_text, encoding="utf-8")
    lines = [line.strip() for line in full_text.splitlines() if line.strip()]

    for idx, line in enumerate(lines):
        lowered = line.lower()
        if any(label in lowered for label in candidate_labels):
            window = " ".join(lines[idx : min(idx + 4, len(lines))])
            value = normalize_money(window)
            if value is not None:
                return value

    # Fallback: take first EUR-like value in page text.
    eur_patterns = [r"€\s*\d[\d.,]*", r"\d[\d.,]*\s*€", r"EUR\s*\d[\d.,]*"]
    for pattern in eur_patterns:
        m = re.search(pattern, full_text, flags=re.IGNORECASE)
        if m:
            value = normalize_money(m.group(0))
            if value is not None:
                return value

    # Last fallback: any money-like number
    any_money = normalize_money(full_text)
    if any_money is not None:
        return any_money

    raise RuntimeError(
        "Impossibile trovare la spesa giornaliera nella pagina Ads. "
        f"Controlla il debug in: {debug_dir / 'last_ads_page_text.txt'}"
    )


def login_and_save_session(config: Config) -> None:
    ensure_parent(config.storage_state_file)

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=False)
        context = browser.new_context()
        page = context.new_page()
        page.goto(config.partner_ads_url, wait_until="domcontentloaded")

        print("Effettua login nel browser aperto, poi premi INVIO in questa finestra.")
        input()

        context.storage_state(path=str(config.storage_state_file))
        browser.close()


def read_spend_from_dashboard(config: Config) -> Decimal:
    if not config.storage_state_file.exists():
        raise RuntimeError(
            f"Sessione non trovata: {config.storage_state_file}. Esegui prima 'auth'."
        )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(storage_state=str(config.storage_state_file))
        page = context.new_page()

        try:
            page.goto(config.partner_ads_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_timeout(5000)
            spend = extract_daily_spend_eur(page, config.state_file.parent)
            return spend
        except PlaywrightTimeoutError as exc:
            raise RuntimeError("Timeout durante apertura Partner Ads dashboard.") from exc
        finally:
            browser.close()


def send_email_alert(config: Config, spend: Decimal) -> None:
    message = EmailMessage()
    message["Subject"] = f"[ALERT Shopify App Ads] Spesa giornaliera {spend} EUR"
    message["From"] = config.smtp_from
    message["To"] = config.smtp_to

    body = "\n".join(
        [
            "La spesa giornaliera delle Shopify App Store Ads ha superato la soglia.",
            "",
            f"Soglia: {config.threshold_eur} EUR",
            f"Spesa rilevata: {spend} EUR",
            f"Pagina monitorata: {config.partner_ads_url}",
            "",
            "Controllo automatico locale.",
        ]
    )

    message.set_content(body)

    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=30) as server:
        if config.smtp_use_tls:
            server.starttls()
        server.login(config.smtp_username, config.smtp_password)
        server.send_message(message)


def run_check(config: Config, force_email: bool = False) -> int:
    spend = read_spend_from_dashboard(config)
    state = read_json(config.state_file, default_value={})

    state["last_check_utc"] = datetime.now(timezone.utc).isoformat()
    state["last_spend_eur"] = str(spend)
    write_json(config.state_file, state)

    print(f"Spesa giornaliera rilevata: {spend} EUR")
    print(f"Soglia impostata: {config.threshold_eur} EUR")

    if force_email or spend > config.threshold_eur:
        send_email_alert(config, spend)
        if force_email:
            print("Alert email inviata (modalita forzata).")
        else:
            print("Alert email inviata.")
    else:
        print("Soglia non superata. Nessuna email inviata.")

    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Monitor Shopify Partner Ads")
    parser.add_argument("command", choices=["auth", "check"], help="auth: salva sessione, check: controlla spesa")
    parser.add_argument(
        "--force-email",
        action="store_true",
        help="Invia email anche se la soglia non e superata (solo con command=check).",
    )
    args = parser.parse_args()

    config = load_config()

    if args.command == "auth":
        login_and_save_session(config)
        print("Sessione salvata con successo.")
        return 0

    if args.command == "check":
        return run_check(config, force_email=args.force_email)

    return 1


if __name__ == "__main__":
    raise SystemExit(main())
