import html
import logging
import requests
from app.core.config import settings

logger = logging.getLogger(__name__)
RESEND_API_URL = "https://api.resend.com/emails"


def send_email(to_email: str, subject: str, html_body: str) -> bool:
    """Send a transactional email via Resend REST API. Never raises on failure."""
    if not settings.RESEND_API_KEY or not to_email:
        return False

    try:
        response = requests.post(
            RESEND_API_URL,
            headers={
                "Authorization": f"Bearer {settings.RESEND_API_KEY}",
                "Content-Type": "application/json",
            },
            json={
                "from": settings.RESEND_FROM_EMAIL,
                "to": [to_email],
                "subject": subject,
                "html": html_body,
            },
            timeout=8,
        )
        if response.status_code >= 400:
            logger.warning(
                "Resend email failed (%s): %s", response.status_code, response.text
            )
            return False
        return True
    except Exception as exc:
        logger.warning("Resend email exception: %s", exc)
        return False


def send_order_confirmation_email(
    to_email: str,
    order_id: int,
    total_amount: float,
    delivery_address: str,
    items: list[tuple[str, int, float]],
) -> bool:
    """Send an order confirmation receipt email to the customer."""
    if not settings.RESEND_API_KEY or not to_email:
        return False

    rows = "".join(
        f"<li>{int(qty)}x {html.escape(name)} — ${subtotal:.2f}</li>"
        for name, qty, subtotal in items
    )
    safe_address = html.escape(delivery_address or "")
    body = f"""
    <div style="font-family:sans-serif;max-width:520px;margin:auto;padding:20px;">
      <h2>Omni Delivery &amp; POS — Order #{order_id}</h2>
      <p>Thank you for your order! Your order has been received.</p>
      <p><strong>Delivery Address:</strong> {safe_address}</p>
      <ul>{rows}</ul>
      <p><strong>Total:</strong> ${total_amount:.2f}</p>
    </div>
    """
    return send_email(
        to_email=to_email,
        subject=f"Order Confirmation #{order_id} - Omni Delivery & POS",
        html_body=body,
    )
