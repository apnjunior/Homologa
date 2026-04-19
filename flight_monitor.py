"""Monitor de preços de passagens São Paulo -> Berlim / Munique -> São Paulo.

Consulta a Amadeus Flight Offers API de hora em hora e envia email para
Junior.sbc@gmail.com com o preço atual. Se o preço baixou em relação à
última checagem, destaca o valor da queda no assunto e no corpo.
"""

from __future__ import annotations

import json
import logging
import os
import smtplib
import time
from datetime import datetime, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

import requests

try:
    from dotenv import load_dotenv

    load_dotenv()
except ImportError:
    pass


ORIGIN = "GRU"
DESTINATION = "BER"
RETURN_ORIGIN = "MUC"
OUTBOUND_DATE = os.getenv("OUTBOUND_DATE", "2026-09-23")
RETURN_DATE = os.getenv("RETURN_DATE", "2026-10-03")
ADULTS = int(os.getenv("ADULTS", "1"))
CURRENCY = os.getenv("CURRENCY", "BRL")

RECIPIENT_EMAIL = os.getenv("RECIPIENT_EMAIL", "Junior.sbc@gmail.com")
HISTORY_FILE = Path(os.getenv("HISTORY_FILE", "price_history.json"))
CHECK_INTERVAL_SECONDS = int(os.getenv("CHECK_INTERVAL_SECONDS", "3600"))

AMADEUS_API_KEY = os.getenv("AMADEUS_API_KEY")
AMADEUS_API_SECRET = os.getenv("AMADEUS_API_SECRET")
AMADEUS_BASE_URL = os.getenv("AMADEUS_BASE_URL", "https://test.api.amadeus.com")

SMTP_HOST = os.getenv("SMTP_HOST", "smtp.gmail.com")
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER = os.getenv("SMTP_USER")
SMTP_PASSWORD = os.getenv("SMTP_PASSWORD")
SENDER_EMAIL = os.getenv("SENDER_EMAIL", SMTP_USER or "")


logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("flight-monitor")


class MonitorError(Exception):
    pass


def get_amadeus_token() -> str:
    if not AMADEUS_API_KEY or not AMADEUS_API_SECRET:
        raise MonitorError("AMADEUS_API_KEY/AMADEUS_API_SECRET não configurados")
    resp = requests.post(
        f"{AMADEUS_BASE_URL}/v1/security/oauth2/token",
        data={
            "grant_type": "client_credentials",
            "client_id": AMADEUS_API_KEY,
            "client_secret": AMADEUS_API_SECRET,
        },
        timeout=30,
    )
    resp.raise_for_status()
    return resp.json()["access_token"]


def search_cheapest_offer(token: str) -> tuple[float | None, dict | None]:
    """Busca a oferta mais barata (viagem aberta: GRU->BER ida, MUC->GRU volta)."""
    payload = {
        "currencyCode": CURRENCY,
        "originDestinations": [
            {
                "id": "1",
                "originLocationCode": ORIGIN,
                "destinationLocationCode": DESTINATION,
                "departureDateTimeRange": {"date": OUTBOUND_DATE},
            },
            {
                "id": "2",
                "originLocationCode": RETURN_ORIGIN,
                "destinationLocationCode": ORIGIN,
                "departureDateTimeRange": {"date": RETURN_DATE},
            },
        ],
        "travelers": [
            {"id": str(i + 1), "travelerType": "ADULT"} for i in range(ADULTS)
        ],
        "sources": ["GDS"],
        "searchCriteria": {"maxFlightOffers": 10},
    }
    resp = requests.post(
        f"{AMADEUS_BASE_URL}/v2/shopping/flight-offers",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        json=payload,
        timeout=60,
    )
    resp.raise_for_status()
    offers = resp.json().get("data", [])
    if not offers:
        return None, None
    offers.sort(key=lambda o: float(o["price"]["grandTotal"]))
    best = offers[0]
    return float(best["price"]["grandTotal"]), best


def format_offer(offer: dict | None) -> str:
    if not offer:
        return "Sem detalhes de voo disponíveis."
    lines = []
    for i, itin in enumerate(offer.get("itineraries", []), 1):
        lines.append(f"Trecho {i}:")
        for seg in itin.get("segments", []):
            lines.append(
                f"  {seg['departure']['iataCode']} {seg['departure']['at']} "
                f"-> {seg['arrival']['iataCode']} {seg['arrival']['at']} "
                f"({seg.get('carrierCode', '')}{seg.get('number', '')})"
            )
    return "\n".join(lines)


def load_history() -> dict:
    if HISTORY_FILE.exists():
        return json.loads(HISTORY_FILE.read_text())
    return {"last_price": None, "lowest_price": None, "checks": []}


def save_history(history: dict) -> None:
    HISTORY_FILE.write_text(json.dumps(history, indent=2, ensure_ascii=False))


def send_email(subject: str, body: str) -> None:
    if not SMTP_USER or not SMTP_PASSWORD:
        raise MonitorError("SMTP_USER/SMTP_PASSWORD não configurados")
    msg = MIMEMultipart()
    msg["From"] = SENDER_EMAIL or SMTP_USER
    msg["To"] = RECIPIENT_EMAIL
    msg["Subject"] = subject
    msg.attach(MIMEText(body, "plain", "utf-8"))
    with smtplib.SMTP(SMTP_HOST, SMTP_PORT) as server:
        server.starttls()
        server.login(SMTP_USER, SMTP_PASSWORD)
        server.sendmail(msg["From"], [RECIPIENT_EMAIL], msg.as_string())
    log.info("Email enviado para %s: %s", RECIPIENT_EMAIL, subject)


def build_message(
    price: float, offer: dict | None, last: float | None, lowest: float | None
) -> tuple[str, str]:
    base_subject = (
        f"[Passagens {ORIGIN}->{DESTINATION} / {RETURN_ORIGIN}->{ORIGIN}] "
        f"{CURRENCY} {price:,.2f}"
    )
    lines = [
        "Monitoramento de passagens aéreas",
        f"Ida:   {ORIGIN} -> {DESTINATION} em {OUTBOUND_DATE}",
        f"Volta: {RETURN_ORIGIN} -> {ORIGIN} em {RETURN_DATE}",
        f"Passageiros: {ADULTS} adulto(s)",
        "",
        f"Preço atual: {CURRENCY} {price:,.2f}",
    ]
    if last is not None:
        diff = price - last
        lines.append(
            f"Preço anterior: {CURRENCY} {last:,.2f} "
            f"(variação {CURRENCY} {diff:+,.2f})"
        )
    if lowest is not None:
        lines.append(f"Menor preço já visto: {CURRENCY} {lowest:,.2f}")
    lines += ["", "Melhor oferta encontrada:", format_offer(offer)]

    subject = base_subject
    if last is not None and price < last:
        drop = last - price
        subject = f"[BAIXOU {CURRENCY} {drop:,.2f}] " + base_subject
        lines.insert(
            0,
            f"ATENÇÃO: o preço baixou {CURRENCY} {drop:,.2f} "
            f"(de {CURRENCY} {last:,.2f} para {CURRENCY} {price:,.2f}).\n",
        )
    return subject, "\n".join(lines)


def run_check() -> None:
    log.info(
        "Checando preços %s %s -> %s | %s %s -> %s",
        ORIGIN, OUTBOUND_DATE, DESTINATION,
        RETURN_ORIGIN, RETURN_DATE, ORIGIN,
    )
    try:
        token = get_amadeus_token()
        price, offer = search_cheapest_offer(token)
    except Exception:
        log.exception("Falha ao consultar preços")
        return

    if price is None:
        log.warning("Nenhuma oferta encontrada nesta checagem")
        return

    history = load_history()
    last = history.get("last_price")
    lowest = history.get("lowest_price")

    subject, body = build_message(price, offer, last, lowest)

    history["checks"].append(
        {"ts": datetime.now(timezone.utc).isoformat(), "price": price}
    )
    history["checks"] = history["checks"][-720:]
    history["last_price"] = price
    if lowest is None or price < lowest:
        history["lowest_price"] = price
    save_history(history)

    try:
        send_email(subject, body)
    except Exception:
        log.exception("Falha ao enviar email")


def main() -> None:
    log.info(
        "Monitor iniciado (destinatário=%s, intervalo=%ds)",
        RECIPIENT_EMAIL, CHECK_INTERVAL_SECONDS,
    )
    while True:
        run_check()
        time.sleep(CHECK_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
