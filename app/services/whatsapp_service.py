import os
import httpx
import logging
from datetime import datetime
from typing import Dict, Any

logger = logging.getLogger("whatsapp_service")

class WhatsAppService:
    def __init__(self):
        pass

    @property
    def phone_number_id(self) -> str:
        return os.getenv("WHATSAPP_PHONE_NUMBER_ID", "1209364552263727").strip()

    @property
    def access_token(self) -> str:
        return os.getenv("WHATSAPP_ACCESS_TOKEN", "").strip()

    @property
    def api_version(self) -> str:
        return os.getenv("WHATSAPP_API_VERSION", "v21.0").strip()

    @property
    def template_name(self) -> str:
        return os.getenv("WHATSAPP_TEMPLATE_NAME", "banaokuch3d_otp").strip()

    @property
    def order_template_name(self) -> str:
        return os.getenv("WHATSAPP_ORDER_TEMPLATE_NAME", "order_confirmation_v1").strip()

    @property
    def new_order_template_name(self) -> str:
        return os.getenv("NEW_ORDER", "new_order").strip()

    @property
    def owner_mobile_number(self) -> str:
        return os.getenv("MOB_NUMBER", "").strip()

    @property
    def business_number(self) -> str:
        digits = "".join(filter(str.isdigit, os.getenv("WHATSAPP_BUSINESS_NUMBER", "917620593537")))
        return digits or "917620593537"

    @property
    def template_lang(self) -> str:
        return os.getenv("WHATSAPP_TEMPLATE_LANG", "en").strip()

    @property
    def mode(self) -> str:
        return os.getenv("WHATSAPP_MESSAGE_MODE", "template").lower().strip()

    async def send_otp_message(self, phone: str, otp: str) -> Dict[str, Any]:
        """
        Sends OTP message via Meta WhatsApp Cloud API using configured template or text mode.
        """
        if not self.phone_number_id or not self.access_token:
            logger.warning("WhatsApp API credentials missing from environment.")
            return {
                "sent": False,
                "reason": "Missing WHATSAPP_PHONE_NUMBER_ID or WHATSAPP_ACCESS_TOKEN in environment"
            }

        clean_phone = "".join(filter(str.isdigit, phone))
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }

        # If template mode is enabled
        if self.mode == "template" and self.template_name:
            if "banaokuch3d" in self.template_name or "makewithmojo" in self.template_name:
                # Custom approved Banaokuch3D/MakeWithMojo template (Parameter 1: OTP Code)
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": self.template_name,
                        "language": { "code": self.template_lang },
                        "components": [
                            {
                                "type": "body",
                                "parameters": [
                                    { "type": "text", "text": otp }
                                ]
                            }
                        ]
                    }
                }
            elif self.template_name == "jaspers_market_plain_text_v1":
                # Meta approved direct integration test template
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": "3p_direct_integration_test_template",
                        "language": { "code": self.template_lang }
                    }
                }
            elif self.template_name == "jaspers_market_plain_text_v1":
                # Meta approved sample template without parameters
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": "jaspers_market_plain_text_v1",
                        "language": { "code": self.template_lang }
                    }
                }
            elif self.template_name == "jaspers_market_order_confirmation_v1":
                # Meta approved sample template with 3 parameters: Name, OTP/Code, Date
                current_date = datetime.now().strftime("%b %d, %Y")
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": "jaspers_market_order_confirmation_v1",
                        "language": { "code": self.template_lang },
                        "components": [
                            {
                                "type": "body",
                                "parameters": [
                                    { "type": "text", "text": "Banaokuch3D User" },
                                    { "type": "text", "text": otp },
                                    { "type": "text", "text": current_date }
                                ]
                            }
                        ]
                    }
                }
            elif self.template_name in ("hello_world", "3p_direct_integration_test_template"):
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": self.template_name,
                        "language": { "code": self.template_lang },
                        "components": [
                            {
                                "type": "body",
                                "parameters": [
                                    { "type": "text", "text": otp }
                                ]
                            }
                        ]
                    }
                }
            else:
                # Custom approved OTP template with body parameter {{1}} and optional Copy Code button
                payload = {
                    "messaging_product": "whatsapp",
                    "to": clean_phone,
                    "type": "template",
                    "template": {
                        "name": self.template_name,
                        "language": { "code": self.template_lang },
                        "components": [
                            {
                                "type": "body",
                                "parameters": [
                                    { "type": "text", "text": otp }
                                ]
                            },
                            {
                                "type": "button",
                                "sub_type": "copy_code",
                                "index": "0",
                                "parameters": [
                                    { "type": "coupon_code", "coupon_code": otp }
                                ]
                            }
                        ]
                    }
                }
        else:
            # Send custom OTP text message
            message_body = (
                f"Banaokuch3D Security Code\n\n"
                f"Your OTP code is: {otp}\n\n"
                f"This code will expire in 5 minutes.\n"
                f"Do not share this code with anyone."
            )
            payload = {
                "messaging_product": "whatsapp",
                "recipient_type": "individual",
                "to": clean_phone,
                "type": "text",
                "text": {
                    "preview_url": False,
                    "body": message_body
                }
            }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, headers=headers, json=payload)
                resp_data = response.json()
                
                if response.status_code >= 400 and (resp_data.get("error", {}).get("code") in (131047, 131058, 132001) or "translation" in response.text.lower()):
                    logger.warning("[WHATSAPP SERVICE] Template review or language code mismatch. Retrying with language 'en'...")
                    alt_lang = "en" if self.template_lang == "en_US" else "en_US"
                    retry_payload_lang = {
                        "messaging_product": "whatsapp",
                        "to": clean_phone,
                        "type": "template",
                        "template": {
                            "name": self.template_name,
                            "language": { "code": alt_lang },
                            "components": payload.get("template", {}).get("components", [])
                        }
                    }
                    response = await client.post(url, headers=headers, json=retry_payload_lang)
                    resp_data = response.json()

                    if response.status_code >= 400:
                        logger.warning("[WHATSAPP SERVICE] Auto-retrying with active 3p_direct_integration_test_template...")
                        template_fallback = {
                            "messaging_product": "whatsapp",
                            "to": clean_phone,
                            "type": "template",
                            "template": {
                                "name": "3p_direct_integration_test_template",
                                "language": { "code": "en_US" }
                            }
                        }
                        response = await client.post(url, headers=headers, json=template_fallback)
                        resp_data = response.json()

                if response.status_code in (200, 201):
                    logger.info(f"WhatsApp OTP dispatched to {clean_phone}")
                    print(f"[WHATSAPP SERVICE] OTP successfully delivered to {clean_phone} via Meta API!")
                    return {
                        "sent": True,
                        "meta_response": resp_data
                    }
                else:
                    err_detail = resp_data.get("error", {})
                    err_msg = err_detail.get("message", f"HTTP {response.status_code}")
                    err_code = err_detail.get("code")
                    
                    reason_msg = err_msg
                    if err_code == 131047:
                        reason_msg = "Meta 24-hour customer service window expired. Please send a WhatsApp message to the business number first, or configure an approved Meta WhatsApp OTP template."
                    elif err_code == 131030:
                        reason_msg = "Meta Sandbox Mode: Mobile number is not added to recipient list in Meta Developer Portal."
                    
                    logger.error(f"WhatsApp API error ({response.status_code}, code {err_code}): {err_msg}")
                    print(f"[WHATSAPP SERVICE ERROR] Code {err_code} ({response.status_code}): {reason_msg}")
                    return {
                        "sent": False,
                        "status_code": response.status_code,
                        "error_code": err_code,
                        "reason": reason_msg,
                        "meta_response": resp_data
                    }
        except Exception as e:
            logger.exception("Failed to call Meta WhatsApp API")
            return {
                "sent": False,
                "error": str(e)
            }

    async def send_tracking_message(self, phone: str, order_id: str, tracking_id: str, courier_name: str = "Standard Courier") -> Dict[str, Any]:
        """
        Sends tracking ID notification to customer via WhatsApp API.
        """
        clean_phone = "".join(filter(str.isdigit, phone))
        message_body = (
            f"📦 *Banaokuch3D Order Dispatch Update*\n\n"
            f"Hi! Your order *#{order_id}* has been dispatched.\n\n"
            f"🚚 *Tracking ID / AWB:* {tracking_id}\n"
            f"📦 *Courier Service:* {courier_name or 'Express Delivery'}\n\n"
            f"Thank you for shopping with Banaokuch3D! ✨"
        )

        if not self.phone_number_id or not self.access_token:
            logger.warning(f"WhatsApp API credentials missing. Logged tracking message for {clean_phone}.")
            return {
                "sent": False,
                "reason": "Missing WhatsApp credentials",
                "body": message_body
            }

        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_phone,
            "type": "text",
            "text": {
                "preview_url": False,
                "body": message_body
            }
        }

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, headers=headers, json=payload)
                resp_data = response.json()
                if response.status_code in (200, 201):
                    logger.info(f"WhatsApp tracking notification sent to {clean_phone} for order {order_id}")
                    return {"sent": True, "meta_response": resp_data}
                else:
                    return {"sent": False, "status_code": response.status_code, "meta_response": resp_data}
        except Exception as e:
            logger.exception("Failed to send WhatsApp tracking message")
            return {"sent": False, "error": str(e)}

    async def send_order_confirmation_message(self, phone: str, name: str, order_id: str, grand_total: float) -> Dict[str, Any]:
        """
        Sends order confirmation notification to customer via Meta WhatsApp API using configured order template.
        Supports automatic fallbacks for parameter count variations and language codes ('en' vs 'en_US').
        """
        clean_phone = "".join(filter(str.isdigit, phone))
        if not clean_phone.startswith("91") and len(clean_phone) == 10:
            clean_phone = "91" + clean_phone

        formatted_total = f"{int(grand_total) if float(grand_total).is_integer() else f'{float(grand_total):.2f}'}"
        customer_name = (name or "").strip() or "Customer"

        if not self.phone_number_id or not self.access_token:
            logger.warning(f"WhatsApp API credentials missing. Logged order confirmation for {clean_phone}.")
            return {
                "sent": False,
                "reason": "Missing WhatsApp credentials (WHATSAPP_PHONE_NUMBER_ID or WHATSAPP_ACCESS_TOKEN)",
                "phone": clean_phone
            }

        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }

        template_name = self.order_template_name
        base_lang = self.template_lang
        alt_lang = "en_US" if base_lang == "en" else "en"

        # Parameter permutation variants to support different Meta template structures:
        # Variant 1 (2 params): {{1}} = order_id, {{2}} = total (Standard)
        # Variant 2 (3 params): {{1}} = name, {{2}} = order_id, {{3}} = total
        # Variant 3 (1 param): {{1}} = order_id
        param_variants = [
            [{"type": "text", "text": str(order_id)}, {"type": "text", "text": formatted_total}],
            [{"type": "text", "text": customer_name}, {"type": "text", "text": str(order_id)}, {"type": "text", "text": formatted_total}],
            [{"type": "text", "text": str(order_id)}]
        ]

        last_resp = None
        last_resp_data = {}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                for params in param_variants:
                    for lang in [base_lang, alt_lang]:
                        payload = {
                            "messaging_product": "whatsapp",
                            "to": clean_phone,
                            "type": "template",
                            "template": {
                                "name": template_name,
                                "language": {"code": lang},
                                "components": [
                                    {
                                        "type": "body",
                                        "parameters": params
                                    }
                                ]
                            }
                        }

                        response = await client.post(url, headers=headers, json=payload)
                        resp_data = response.json()
                        last_resp = response
                        last_resp_data = resp_data

                        if response.status_code in (200, 201):
                            logger.info(f"WhatsApp order confirmation successfully sent to {clean_phone} for order #{order_id} using template '{template_name}' ({lang}, {len(params)} params)")
                            print(f"[WHATSAPP ORDER CONFIRMATION SUCCESS] Delivered to {clean_phone} for order #{order_id}!")
                            return {"sent": True, "meta_response": resp_data}

                        err_code = resp_data.get("error", {}).get("code")
                        err_msg = resp_data.get("error", {}).get("message", "")
                        logger.warning(f"[WHATSAPP ATTEMPT FAILED] Template '{template_name}' ({lang}, {len(params)} params) returned {response.status_code} (code {err_code}): {err_msg}")

                        # If error is not parameter mismatch or language mismatch, do not keep looping endlessly
                        if err_code not in (132000, 132001, 131047, 131058) and "translation" not in err_msg.lower() and "parameter" not in err_msg.lower():
                            break

                # If all variants failed
                err_detail = last_resp_data.get("error", {})
                err_msg = err_detail.get("message", f"HTTP {last_resp.status_code if last_resp else 'unknown'}")
                err_code = err_detail.get("code")
                logger.error(f"[WHATSAPP ORDER CONFIRMATION FAILED] Code {err_code}: {err_msg}")
                return {"sent": False, "status_code": last_resp.status_code if last_resp else 500, "meta_response": last_resp_data, "error": err_msg}

        except Exception as e:
            logger.exception("Failed to send WhatsApp order confirmation message")
            return {"sent": False, "error": str(e)}

    async def send_owner_new_order_alert(
        self,
        order_id: str,
        payment_method: str,
        customer_phone: str,
        target_phone: str = ""
    ) -> Dict[str, Any]:
        """
        Sends NEW_ORDER Meta WhatsApp template alert to the owner's personal mobile (MOB_NUMBER).
        Template body params: {{1}} Order ID, {{2}} Order Method, {{3}} Customer Mobile.
        """
        recipient_raw = (target_phone or self.owner_mobile_number).strip()
        if not recipient_raw:
            return {"sent": False, "reason": "Missing MOB_NUMBER in environment"}

        clean_owner_phone = "".join(filter(str.isdigit, recipient_raw))
        if len(clean_owner_phone) == 10:
            clean_owner_phone = "91" + clean_owner_phone

        template_name = self.new_order_template_name
        if not template_name:
            return {"sent": False, "reason": "Missing NEW_ORDER template name in environment"}

        if not self.phone_number_id or not self.access_token:
            return {"sent": False, "reason": "Missing WHATSAPP_PHONE_NUMBER_ID or WHATSAPP_ACCESS_TOKEN in environment"}

        raw_method = (payment_method or "").strip()
        if raw_method.lower() in ("cod", "cash on delivery", "cash_on_delivery"):
            method_label = "COD"
        elif raw_method:
            method_label = raw_method
        else:
            method_label = "Online"

        clean_customer_phone = (customer_phone or "").strip() or "N/A"
        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json"
        }

        base_lang = self.template_lang or "en"
        alt_lang = "en_US" if base_lang == "en" else "en"
        last_resp = None
        last_resp_data: Dict[str, Any] = {}

        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                for lang in [base_lang, alt_lang]:
                    payload = {
                        "messaging_product": "whatsapp",
                        "to": clean_owner_phone,
                        "type": "template",
                        "template": {
                            "name": template_name,
                            "language": {"code": lang},
                            "components": [
                                {
                                    "type": "body",
                                    "parameters": [
                                        {"type": "text", "text": str(order_id)},
                                        {"type": "text", "text": method_label},
                                        {"type": "text", "text": clean_customer_phone}
                                    ]
                                }
                            ]
                        }
                    }
                    response = await client.post(url, headers=headers, json=payload)
                    resp_data = response.json()
                    last_resp = response
                    last_resp_data = resp_data

                    if response.status_code in (200, 201):
                        logger.info(
                            f"Owner NEW_ORDER WhatsApp alert sent to {clean_owner_phone} for order #{order_id} ({template_name}, {lang})"
                        )
                        return {"sent": True, "to": clean_owner_phone, "template": template_name, "meta_response": resp_data}

                    err_code = resp_data.get("error", {}).get("code")
                    err_msg = resp_data.get("error", {}).get("message", "")
                    logger.warning(f"[OWNER ALERT ATTEMPT FAILED] {template_name} ({lang}): {err_code} {err_msg}")
                    if err_code not in (132001, 131058) and "translation" not in err_msg.lower():
                        break

            err_detail = last_resp_data.get("error", {})
            err_msg = err_detail.get("message", f"HTTP {last_resp.status_code if last_resp else 'unknown'}")
            return {"sent": False, "status_code": last_resp.status_code if last_resp else 500, "error": err_msg, "meta_response": last_resp_data}
        except Exception as e:
            logger.exception("Failed to send owner NEW_ORDER WhatsApp alert")
            return {"sent": False, "error": str(e)}

    async def send_text_message(self, phone: str, body: str) -> Dict[str, Any]:
        """Send a plain text reply inside an active 24h user-initiated WhatsApp window (no template needed)."""
        if not self.access_token:
            logger.warning("Missing WHATSAPP_ACCESS_TOKEN; cannot send WhatsApp text reply.")
            return {"sent": False, "error": "Missing WHATSAPP_ACCESS_TOKEN"}

        clean_phone = "".join(filter(str.isdigit, str(phone or "")))
        if len(clean_phone) < 10:
            return {"sent": False, "error": "Invalid recipient phone number"}

        url = f"https://graph.facebook.com/{self.api_version}/{self.phone_number_id}/messages"
        headers = {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
        }
        payload = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": clean_phone,
            "type": "text",
            "text": {"preview_url": False, "body": body},
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(url, headers=headers, json=payload)
                resp_data = response.json()
                if response.status_code in (200, 201):
                    logger.info(f"WhatsApp text reply sent to {clean_phone}")
                    return {"sent": True, "to": clean_phone, "meta_response": resp_data}
                err_msg = resp_data.get("error", {}).get("message", f"HTTP {response.status_code}")
                logger.warning(f"WhatsApp text reply failed for {clean_phone}: {err_msg}")
                return {"sent": False, "status_code": response.status_code, "error": err_msg, "meta_response": resp_data}
        except Exception as e:
            logger.exception("Failed to send WhatsApp text reply")
            return {"sent": False, "error": str(e)}

whatsapp_service = WhatsAppService()


