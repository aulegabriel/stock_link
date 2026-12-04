import re
from urllib.parse import quote


def normalize_phone(number, country_code="234"):
    """Turn a Nigerian phone number into international digits for WhatsApp.

    '0803 123 4567'   -> '2348031234567'
    '+234 803 123 4567' -> '2348031234567'
    '8031234567'      -> '2348031234567'
    """
    digits = re.sub(r"\D", "", number or "")
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("0") and len(digits) == 11:
        digits = country_code + digits[1:]
    elif len(digits) == 10 and not digits.startswith(country_code):
        digits = country_code + digits
    return digits


def whatsapp_link(number, message=""):
    """Build a click-to-chat link (https://wa.me/...) with an optional pre-filled message."""
    digits = normalize_phone(number)
    if not digits:
        return ""
    url = f"https://wa.me/{digits}"
    if message:
        url += "?text=" + quote(message)
    return url
