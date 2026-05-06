import json
import os
import smtplib
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from email.message import EmailMessage
from pathlib import Path
from typing import Dict, List, Tuple

import requests
from dotenv import load_dotenv


@dataclass
class Config:
    shop_domain: str
    admin_token: str
    api_version: str
    alert_threshold_eur: Decimal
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


def load_config() -> Config:
    load_dotenv()

    return Config(
        shop_domain=os.environ["SHOPIFY_SHOP_DOMAIN"],
        admin_token=os.environ["SHOPIFY_ADMIN_TOKEN"],
        api_version=os.getenv("SHOPIFY_API_VERSION", "2025-10"),
        alert_threshold_eur=Decimal(os.getenv("ALERT_THRESHOLD_EUR", "20")),
        smtp_host=os.environ["SMTP_HOST"],
        smtp_port=int(os.getenv("SMTP_PORT", "587")),
        smtp_username=os.environ["SMTP_USERNAME"],
        smtp_password=os.environ["SMTP_PASSWORD"],
        smtp_from=os.environ["SMTP_FROM"],
        smtp_to=os.environ["SMTP_TO"],
        smtp_use_tls=parse_bool(os.getenv("SMTP_USE_TLS", "true"), default=True),
        state_file=Path(os.getenv("STATE_FILE", "state/shopify_ads_state.json")),
    )


def shopify_graphql(config: Config, query: str, variables: dict) -> dict:
    url = f"https://{config.shop_domain}/admin/api/{config.api_version}/graphql.json"
    headers = {
        "X-Shopify-Access-Token": config.admin_token,
        "Content-Type": "application/json",
    }
    response = requests.post(
        url,
        headers=headers,
        json={"query": query, "variables": variables},
        timeout=30,
    )
    response.raise_for_status()
    payload = response.json()

    if "errors" in payload and payload["errors"]:
        raise RuntimeError(f"Shopify GraphQL errors: {payload['errors']}")

    return payload["data"]


def fetch_marketing_activities(config: Config) -> List[dict]:
    query = """
    query MarketingActivities($first: Int!, $after: String) {
      marketingActivities(first: $first, after: $after) {
        pageInfo {
          hasNextPage
          endCursor
        }
        nodes {
          id
          title
          sourceAndMedium
          status
          adSpend {
            amount
            currencyCode
          }
        }
      }
    }
    """

    activities = []
    after = None

    while True:
        data = shopify_graphql(config, query, {"first": 100, "after": after})
        connection = data["marketingActivities"]
        activities.extend(connection["nodes"])

        if not connection["pageInfo"]["hasNextPage"]:
            break
        after = connection["pageInfo"]["endCursor"]

    return activities


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)


def load_state(path: Path) -> dict:
    if not path.exists():
        return {"activities": {}, "last_run_utc": None}
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def save_state(path: Path, state: dict) -> None:
    ensure_parent(path)
    with path.open("w", encoding="utf-8") as f:
        json.dump(state, f, indent=2)


def safe_decimal(value: str) -> Decimal:
    try:
        return Decimal(value)
    except (InvalidOperation, TypeError):
        return Decimal("0")


def compute_daily_delta(
    activities: List[dict],
    state: dict,
) -> Tuple[Decimal, List[dict], dict]:
    prev_activities: Dict[str, dict] = state.get("activities", {})
    new_state_activities: Dict[str, dict] = {}

    total_delta_eur = Decimal("0")
    details = []

    for activity in activities:
        activity_id = activity["id"]
        ad_spend = activity.get("adSpend")
        if not ad_spend:
            continue

        currency = ad_spend.get("currencyCode")
        current_amount = safe_decimal(ad_spend.get("amount"))

        previous_amount = safe_decimal(prev_activities.get(activity_id, {}).get("amount", "0"))
        delta = current_amount - previous_amount

        if delta < 0:
            delta = Decimal("0")

        if currency == "EUR":
            total_delta_eur += delta

        new_state_activities[activity_id] = {
            "amount": str(current_amount),
            "currencyCode": currency,
            "title": activity.get("title") or "(senza titolo)",
        }

        if delta > 0:
            details.append(
                {
                    "id": activity_id,
                    "title": activity.get("title") or "(senza titolo)",
                    "source": activity.get("sourceAndMedium") or "n/d",
                    "currency": currency,
                    "delta": str(delta),
                }
            )

    new_state = {
        "activities": new_state_activities,
        "last_run_utc": datetime.now(timezone.utc).isoformat(),
    }

    return total_delta_eur, details, new_state


def send_email_alert(config: Config, total_delta_eur: Decimal, details: List[dict]) -> None:
    message = EmailMessage()
    message["Subject"] = f"[ALERT Shopify Ads] Spesa giornaliera {total_delta_eur} EUR"
    message["From"] = config.smtp_from
    message["To"] = config.smtp_to

    lines = [
        "La spesa ads giornaliera ha superato la soglia impostata.",
        "",
        f"Soglia: {config.alert_threshold_eur} EUR",
        f"Spesa giornaliera stimata: {total_delta_eur} EUR",
        "",
        "Dettaglio attività con incremento:",
    ]

    if details:
        for d in details:
            lines.append(f"- {d['title']} ({d['source']}): +{d['delta']} {d['currency']}")
    else:
        lines.append("- Nessun dettaglio disponibile")

    lines.append("")
    lines.append("Controllo automatico Shopify Ads Monitor")

    message.set_content("\n".join(lines))

    with smtplib.SMTP(config.smtp_host, config.smtp_port, timeout=30) as server:
        if config.smtp_use_tls:
            server.starttls()
        server.login(config.smtp_username, config.smtp_password)
        server.send_message(message)


def main() -> int:
    config = load_config()

    activities = fetch_marketing_activities(config)
    state = load_state(config.state_file)

    total_delta_eur, details, new_state = compute_daily_delta(activities, state)

    save_state(config.state_file, new_state)

    print(f"Spesa giornaliera stimata (EUR): {total_delta_eur}")
    print(f"Soglia alert (EUR): {config.alert_threshold_eur}")

    if total_delta_eur > config.alert_threshold_eur:
        send_email_alert(config, total_delta_eur, details)
        print("Alert email inviata.")
    else:
        print("Soglia non superata. Nessuna email inviata.")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
