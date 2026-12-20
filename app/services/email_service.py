import os
import html
import ssl
import time
import socket
import smtplib
import logging
import httpx
from email.message import EmailMessage
from typing import Dict, Any, Optional, Tuple
from dotenv import load_dotenv

# Ensure environment variables are loaded
load_dotenv()

logger = logging.getLogger("banaokuch3d.email")

class EmailService:
    def __init__(self):
        pass

    @property
    def smtp_server(self) -> str:
        return os.getenv("SMTP_SERVER", "smtp.gmail.com").strip()

    @property
    def smtp_port(self) -> int:
        try:
            return int(os.getenv("SMTP_PORT", "587").strip())
        except ValueError:
            return 587

    @property
    def smtp_username(self) -> str:
        return (os.getenv("SMTP_USERNAME") or os.getenv("SMTP_EMAIL") or "").strip()

    @property
    def smtp_password(self) -> str:
        return os.getenv("SMTP_PASSWORD", "").strip()

    @property
    def sender_email(self) -> str:
        return (os.getenv("SENDER_EMAIL") or self.smtp_username or "support@banaokuch3d.com").strip()

    @property
    def sender_name(self) -> str:
        return os.getenv("SENDER_NAME", "Banaokuch3D").strip()

    @property
    def gmail_webhook_url(self) -> str:
        return os.getenv("GMAIL_WEBHOOK_URL", "").strip().strip('"').strip("'")

    @property
    def gmail_webhook_secret(self) -> str:
        return os.getenv("GMAIL_WEBHOOK_SECRET", "").strip().strip('"').strip("'")

    @property
    def resend_api_key(self) -> str:
        return os.getenv("RESEND_API_KEY", "").strip()

    @property
    def brevo_api_key(self) -> str:
        return os.getenv("BREVO_API_KEY", "").strip()

    def is_configured(self) -> bool:
        load_dotenv()
        if self.gmail_webhook_url or self.resend_api_key or self.brevo_api_key:
            return True
        has_pass = bool(self.smtp_password)
        has_user = bool(self.smtp_username)
        if not (has_pass and has_user):
            logger.warning("[EMAIL SERVICE] No email provider configured (GMAIL_WEBHOOK_URL / BREVO_API_KEY / RESEND_API_KEY / SMTP_PASSWORD missing)")
            return False
        return True

    def generate_plain_text(self, order: Dict[str, Any]) -> str:
        order_id = order.get("order_id") or order.get("_id") or "N/A"
        customer_name = order.get("name") or "Valued Customer"
        grand_total = float(order.get("grand_total") or 0.0)
        items = order.get("items") or []

        text = f"Hi {customer_name},\n\n"
        text += f"Thank you for your order #{order_id} at Banaokuch3D!\n\n"
        text += "ORDER SUMMARY:\n"
        for item in items:
            title = item.get("title") or "Item"
            qty = item.get("quantity") or 1
            price = float(item.get("price") or 0.0)
            text += f"- {title} x{qty} @ Rs.{price:,.2f}\n"
        text += f"\nGrand Total: Rs.{grand_total:,.2f}\n\n"
        text += "Shipping Address:\n"
        text += f"{order.get('address', '')}\n\n"
        contact_note = f"reply to this email or contact us at {self.sender_email}." if os.getenv("SENDER_EMAIL") else "reply directly to this email."
        text += f"If you have any questions, {contact_note}\n\n"
        text += "Best regards,\nBanaokuch3D Team"
        return text

    def generate_invoice_html(self, order: Dict[str, Any]) -> str:
        order_id = html.escape(str(order.get("order_id") or order.get("_id") or "N/A"))
        customer_name = html.escape(str(order.get("name") or "Valued Customer"))
        customer_email = html.escape(str(order.get("email") or ""))
        customer_phone = html.escape(str(order.get("phone") or ""))
        address = html.escape(str(order.get("address") or ""))
        payment_method = html.escape(str((order.get("payment_method") or "COD").upper()))
        payment_status = html.escape(str((order.get("payment_status") or "pending").capitalize()))
        order_status = html.escape(str(order.get("status") or "Processing"))
        created_at = order.get("created_at") or "Today"
        if hasattr(created_at, "strftime"):
            created_at = created_at.strftime("%B %d, %Y - %I:%M %p")
        elif isinstance(created_at, str):
            created_at = created_at.split("T")[0]

        grand_total = float(order.get("grand_total") or 0.0)
        items = order.get("items") or []

        # Generate items rows
        items_rows_html = ""
        items_subtotal = 0.0
        for item in items:
            raw_title = str(item.get("title") or "Product Item")
            title = html.escape(raw_title)
            price = float(item.get("price") or 0.0)
            quantity = int(item.get("quantity") or 1)
            selected_size = html.escape(str(item.get("selected_size") or ""))
            raw_thumb = str(item.get("thumbnail") or "").strip()
            safe_thumb = raw_thumb if (raw_thumb.startswith(("https://", "http://")) and '"' not in raw_thumb and "'" not in raw_thumb and "<" not in raw_thumb) else ""
            line_total = price * quantity
            items_subtotal += line_total

            size_badge = f'<br><span style="font-size: 11px; color: #64748b; background: #f1f5f9; padding: 2px 6px; border-radius: 4px;">Size: {selected_size}</span>' if selected_size else ""
            img_html = f'<img src="{html.escape(safe_thumb)}" alt="{title}" style="width: 48px; height: 48px; object-fit: cover; border-radius: 6px; margin-right: 12px; vertical-align: middle;">' if safe_thumb else ""

            items_rows_html += f"""
            <tr style="border-bottom: 1px solid #e2e8f0;">
                <td style="padding: 12px 8px; font-size: 13px; color: #0f172a;">
                    <div style="display: flex; align-items: center;">
                        {img_html}
                        <div>
                            <strong>{title}</strong>
                            {size_badge}
                        </div>
                    </div>
                </td>
                <td style="padding: 12px 8px; font-size: 13px; color: #475569; text-align: center;">{quantity}</td>
                <td style="padding: 12px 8px; font-size: 13px; color: #475569; text-align: right;">₹{price:,.2f}</td>
                <td style="padding: 12px 8px; font-size: 13px; font-weight: 700; color: #0f172a; text-align: right;">₹{line_total:,.2f}</td>
            </tr>
            """

        delivery_fee = grand_total - items_subtotal if grand_total > items_subtotal else 0.0
        delivery_html = f"₹{delivery_fee:,.2f}" if delivery_fee > 0 else '<span style="color: #16a34a; font-weight: 700;">FREE</span>'

        html_content = f"""
        <!DOCTYPE html>
        <html>
        <head>
            <meta charset="utf-8">
            <meta name="viewport" content="width=device-width, initial-scale=1.0">
            <title>Order Invoice - Banaokuch3D</title>
        </head>
        <body style="margin: 0; padding: 0; font-family: 'Segoe UI', Arial, sans-serif; background-color: #f8fafc; color: #0f172a;">
            <div style="max-width: 600px; margin: 20px auto; background: #ffffff; border-radius: 12px; overflow: hidden; border: 1px solid #e2e8f0; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.05);">
                
                <!-- Header Banner -->
                <div style="background: #0f172a; padding: 24px 32px; text-align: center; color: #ffffff;">
                    <h1 style="margin: 0; font-size: 22px; font-weight: 800; letter-spacing: 1px; text-transform: uppercase;">BANAOKUCH3D</h1>
                    <p style="margin: 6px 0 0 0; font-size: 12px; color: #cbd5e1; letter-spacing: 0.5px;">ORDER CONFIRMATION &amp; SUMMARY</p>
                </div>

                <!-- Content Area -->
                <div style="padding: 28px 32px;">
                    
                    <!-- Greeting -->
                    <h2 style="margin: 0 0 8px 0; font-size: 18px; color: #0f172a;">Thank you for your order, {customer_name}</h2>
                    <p style="margin: 0 0 24px 0; font-size: 14px; color: #475569; line-height: 1.5;">
                        Your order <strong style="color: #0284c7;">#{order_id}</strong> has been confirmed and is being prepared by our team.
                    </p>

                    <!-- Order Info Box -->
                    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 16px 20px; margin-bottom: 24px;">
                        <table style="width: 100%; border-collapse: collapse; font-size: 13px;">
                            <tr>
                                <td style="padding: 4px 0; color: #64748b; width: 40%;"><strong>Order Number:</strong></td>
                                <td style="padding: 4px 0; color: #0f172a; font-weight: 700;">#{order_id}</td>
                            </tr>
                            <tr>
                                <td style="padding: 4px 0; color: #64748b;"><strong>Order Date:</strong></td>
                                <td style="padding: 4px 0; color: #0f172a;">{created_at}</td>
                            </tr>
                            <tr>
                                <td style="padding: 4px 0; color: #64748b;"><strong>Payment Method:</strong></td>
                                <td style="padding: 4px 0; color: #0f172a;">{payment_method}</td>
                            </tr>
                            <tr>
                                <td style="padding: 4px 0; color: #64748b;"><strong>Payment Status:</strong></td>
                                <td style="padding: 4px 0;">
                                    <span style="background: {'#dcfce7' if payment_status.lower() in ['paid','success'] else '#fef3c7'}; color: {'#166534' if payment_status.lower() in ['paid','success'] else '#92400e'}; font-size: 11px; font-weight: 800; padding: 2px 8px; border-radius: 12px; text-transform: uppercase;">
                                        {payment_status}
                                    </span>
                                </td>
                            </tr>
                        </table>
                    </div>

                    <!-- Customer & Shipping Info -->
                    <div style="display: flex; margin-bottom: 24px; gap: 16px;">
                        <div style="flex: 1; background: #ffffff; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px;">
                            <h4 style="margin: 0 0 6px 0; font-size: 12px; color: #64748b; text-transform: uppercase; letter-spacing: 0.5px;">Shipping Address</h4>
                            <p style="margin: 0; font-size: 13px; color: #0f172a; line-height: 1.4;">
                                <strong>{customer_name}</strong><br>
                                {address}<br>
                                Phone: {customer_phone}
                            </p>
                        </div>
                    </div>

                    <!-- Items Table -->
                    <h3 style="margin: 0 0 12px 0; font-size: 15px; color: #0f172a; border-bottom: 2px solid #0f172a; padding-bottom: 6px;">Order Items</h3>
                    <table style="width: 100%; border-collapse: collapse; margin-bottom: 24px;">
                        <thead>
                            <tr style="background: #f1f5f9; text-align: left;">
                                <th style="padding: 10px 8px; font-size: 12px; font-weight: 700; color: #475569; border-radius: 4px 0 0 4px;">ITEM</th>
                                <th style="padding: 10px 8px; font-size: 12px; font-weight: 700; color: #475569; text-align: center;">QTY</th>
                                <th style="padding: 10px 8px; font-size: 12px; font-weight: 700; color: #475569; text-align: right;">PRICE</th>
                                <th style="padding: 10px 8px; font-size: 12px; font-weight: 700; color: #475569; text-align: right; border-radius: 0 4px 4px 0;">TOTAL</th>
                            </tr>
                        </thead>
                        <tbody>
                            {items_rows_html}
                        </tbody>
                    </table>

                    <!-- Pricing Summary -->
                    <div style="max-width: 260px; margin-left: auto; margin-bottom: 28px;">
                        <table style="width: 100%; font-size: 13px;">
                            <tr>
                                <td style="padding: 4px 0; color: #64748b;">Subtotal:</td>
                                <td style="padding: 4px 0; text-align: right; color: #0f172a; font-weight: 600;">₹{items_subtotal:,.2f}</td>
                            </tr>
                            <tr>
                                <td style="padding: 4px 0; color: #64748b;">Delivery Fee:</td>
                                <td style="padding: 4px 0; text-align: right;">{delivery_html}</td>
                            </tr>
                            <tr style="border-top: 2px solid #0f172a; font-size: 16px;">
                                <td style="padding: 10px 0 0 0; color: #0f172a; font-weight: 800;">Grand Total:</td>
                                <td style="padding: 10px 0 0 0; text-align: right; color: #0284c7; font-weight: 800;">₹{grand_total:,.2f}</td>
                            </tr>
                        </table>
                    </div>

                    <!-- Contact & Support Card -->
                    <div style="background: #f8fafc; border: 1px solid #e2e8f0; border-radius: 8px; padding: 14px 16px; text-align: center; margin-bottom: 20px;">
                        <p style="margin: 0; font-size: 13px; color: #334155;">
                            Have a question about your order? Just reply directly to this email{f' or write to <a href="mailto:{self.sender_email}" style="color: #0284c7; font-weight: 700; text-decoration: none;">{self.sender_email}</a>' if os.getenv("SENDER_EMAIL") else ''}.
                        </p>
                    </div>

                </div>

                <!-- Footer -->
                <div style="background: #f8fafc; border-top: 1px solid #e2e8f0; padding: 18px; text-align: center; font-size: 12px; color: #94a3b8;">
                    <p style="margin: 0 0 4px 0; font-weight: 700; color: #64748b;">Banaokuch3D Store</p>
                    <p style="margin: 0;">3D Printed in India</p>
                </div>

            </div>
        </body>
        </html>
        """
        return html_content

    def _connect_ipv4_socket(self, host: str, port: int, timeout: float) -> socket.socket:
        """Resolve IPv4-only addresses to avoid IPv6 [Errno 101] Network is unreachable inside containers."""
        last_err = None
        for res in socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM):
            af, socktype, proto, _, sa = res
            sock = None
            try:
                sock = socket.socket(af, socktype, proto)
                sock.settimeout(timeout)
                sock.connect(sa)
                return sock
            except OSError as exc:
                last_err = exc
                if sock:
                    try:
                        sock.close()
                    except OSError:
                        pass
        if last_err:
            raise last_err
        return socket.create_connection((host, port), timeout)

    def _send_via_https_relay(self, recipient: str, subject: str, plain_body: str, html_body: str) -> Tuple[bool, str]:
        """Try HTTPS (port 443) email transports that are never blocked on Render Free tier."""
        if self.gmail_webhook_url:
            try:
                resp = httpx.post(
                    self.gmail_webhook_url,
                    json={
                        "to": recipient,
                        "subject": subject,
                        "html": html_body,
                        "text": plain_body,
                        "sender_name": self.sender_name,
                        "secret": self.gmail_webhook_secret,
                    },
                    follow_redirects=True,
                    timeout=20.0,
                )
                if resp.status_code in (200, 201):
                    try:
                        data = resp.json()
                    except Exception:
                        return False, "Gmail Webhook returned non-JSON (check Apps Script 'Who has access: Anyone' & authorization)."
                    if data.get("ok") is True and not data.get("error"):
                        return True, "Sent via Gmail Apps Script HTTPS Relay"
                    return False, f"Gmail Webhook error: {data.get('error') or resp.text[:200]}"
                return False, f"Gmail Webhook HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as exc:
                return False, f"Gmail Webhook failed: {exc}"

        if self.brevo_api_key:
            try:
                resp = httpx.post(
                    "https://api.brevo.com/v3/smtp/email",
                    headers={
                        "api-key": self.brevo_api_key,
                        "Content-Type": "application/json",
                    },
                    json={
                        "sender": {"name": self.sender_name, "email": self.sender_email},
                        "to": [{"email": recipient}],
                        "subject": subject,
                        "htmlContent": html_body,
                        "textContent": plain_body,
                    },
                    timeout=15.0,
                )
                if resp.status_code in (200, 201, 202):
                    return True, "Sent via Brevo HTTPS API"
                return False, f"Brevo HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as exc:
                return False, f"Brevo API failed: {exc}"

        if self.resend_api_key:
            try:
                from_addr = os.getenv("RESEND_FROM_EMAIL", "").strip() or f"{self.sender_name} <onboarding@resend.dev>"
                resp = httpx.post(
                    "https://api.resend.com/emails",
                    headers={
                        "Authorization": f"Bearer {self.resend_api_key}",
                        "Content-Type": "application/json",
                    },
                    json={
                        "from": from_addr,
                        "to": [recipient],
                        "reply_to": self.sender_email,
                        "subject": subject,
                        "html": html_body,
                        "text": plain_body,
                    },
                    timeout=15.0,
                )
                if resp.status_code in (200, 201):
                    return True, "Sent via Resend HTTPS API"
                return False, f"Resend HTTP {resp.status_code}: {resp.text[:200]}"
            except Exception as exc:
                return False, f"Resend API failed: {exc}"

        return False, "No HTTPS relay configured"

    def _make_ipv4_smtp_classes(self):
        connect_ipv4 = self._connect_ipv4_socket

        class _IPv4SMTP(smtplib.SMTP):
            def _get_socket(self, host, port, timeout):
                return connect_ipv4(host, port, timeout)

        class _IPv4SMTP_SSL(smtplib.SMTP_SSL):
            def _get_socket(self, host, port, timeout):
                new_socket = connect_ipv4(host, port, timeout)
                return self.context.wrap_socket(new_socket, server_hostname=self._host)

        return _IPv4SMTP, _IPv4SMTP_SSL

    def send_order_invoice_with_details(self, order: Dict[str, Any]) -> Tuple[bool, str]:
        recipient_email = (order.get("email") or "").strip()
        if not recipient_email or "@" not in recipient_email:
            msg = f"No valid recipient email found in order {order.get('order_id')}"
            logger.warning(f"[EMAIL SERVICE] Skipping email dispatch: {msg}")
            return False, msg

        if not self.is_configured():
            msg = "Email credentials not configured (set GMAIL_WEBHOOK_URL, BREVO_API_KEY, RESEND_API_KEY, or SMTP credentials)."
            logger.warning(f"[EMAIL SERVICE] {msg}")
            return False, msg

        order_id = order.get("order_id") or order.get("_id") or "N/A"
        subject = f"Banaokuch3D Order #{order_id} Confirmed"
        plain_body = self.generate_plain_text(order)
        html_body = self.generate_invoice_html(order)

        # 1) Prefer HTTPS port 443 relay if configured (works on Render Free tier without blocked SMTP ports)
        if self.gmail_webhook_url or self.brevo_api_key or self.resend_api_key:
            ok, info = self._send_via_https_relay(recipient_email, subject, plain_body, html_body)
            if ok:
                logger.info(f"[EMAIL SUCCESS] {info} -> {recipient_email} (Order #{order_id})")
                return True, info
            logger.warning(f"[EMAIL RELAY WARNING] {info}")
            return False, info

        # 2) Direct IPv4 SMTP fallback
        try:
            msg = EmailMessage()
            msg["Subject"] = subject
            msg["From"] = f"{self.sender_name} <{self.sender_email}>"
            msg["To"] = recipient_email
            msg["Reply-To"] = self.sender_email
            msg["Message-ID"] = f"<{order_id}.{int(time.time())}@banaokuch3d.com>"
            msg["X-Mailer"] = "Banaokuch3D Dispatcher"
            msg["Auto-Submitted"] = "auto-generated"
            msg["List-Unsubscribe"] = f"<mailto:{self.sender_email}?subject=Unsubscribe>"

            msg.set_content(plain_body)
            msg.add_alternative(html_body, subtype="html")

            logger.info(f"[EMAIL SERVICE] Connecting via IPv4 to {self.smtp_server}:{self.smtp_port} for {recipient_email}...")
            _IPv4SMTP, _IPv4SMTP_SSL = self._make_ipv4_smtp_classes()

            if self.smtp_port == 465:
                with _IPv4SMTP_SSL(self.smtp_server, self.smtp_port, timeout=15, context=ssl.create_default_context()) as server:
                    server.ehlo()
                    server.login(self.smtp_username, self.smtp_password)
                    server.send_message(msg)
            else:
                with _IPv4SMTP(self.smtp_server, self.smtp_port, timeout=15) as server:
                    server.ehlo()
                    server.starttls(context=ssl.create_default_context())
                    server.ehlo()
                    server.login(self.smtp_username, self.smtp_password)
                    server.send_message(msg)

            logger.info(f"[EMAIL SUCCESS] Sent invoice email to {recipient_email} for order #{order_id}")
            return True, f"Invoice email sent to {recipient_email}"
        except Exception as e:
            err_detail = str(e)
            if "101" in err_detail or "unreachable" in err_detail.lower() or "timed out" in err_detail.lower():
                err_detail = (
                    f"{e} — Render Free tier blocks outbound SMTP ports (465/587). "
                    "Set GMAIL_WEBHOOK_URL (free Google Apps Script relay over HTTPS) or BREVO_API_KEY / RESEND_API_KEY on Render."
                )
            logger.error(f"[EMAIL ERROR] Failed to send invoice email to {recipient_email}: {err_detail}")
            return False, err_detail

    def send_order_invoice(self, order: Dict[str, Any]) -> bool:
        ok, _ = self.send_order_invoice_with_details(order)
        return ok

email_service = EmailService()
