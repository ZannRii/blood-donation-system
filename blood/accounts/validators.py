import re
from pathlib import Path

from django.core.exceptions import ValidationError
from django.utils.translation import gettext_lazy as _


MYANMAR_DIGITS = str.maketrans("၀၁၂၃၄၅၆၇၈၉", "0123456789")
NRC_TYPES = ("N", "P", "E")

TOWNSHIP_LATIN = r"[A-Z]{2,6}"
TOWNSHIP_MYANMAR = r"[\u1000-\u109F]{1,6}"

NRC_PATTERN = re.compile(
    rf"^(?P<state>\d{{1,2}})/(?P<township>({TOWNSHIP_LATIN}|{TOWNSHIP_MYANMAR}))"
    rf"\((?P<type>[{''.join(NRC_TYPES)}])\)(?P<number>\d{{6}})$"
)

MYANMAR_PHONE_PATTERN = re.compile(r"^(?:\+?95|0)9\d{7,9}$")
NRC_IMAGE_EXTENSIONS = {'.jpg', '.jpeg', '.png', '.webp'}
NRC_IMAGE_MAX_BYTES = 5 * 1024 * 1024


def normalize_nrc(value: str) -> str:
    if not value:
        return value
    cleaned = value.strip().replace(" ", "")
    cleaned = cleaned.translate(MYANMAR_DIGITS)
    return cleaned.upper()


def normalize_myanmar_phone(value: str) -> str:
    if not value:
        return value
    cleaned = re.sub(r"[\s\-()]", "", value.strip())
    return cleaned


def validate_myanmar_phone(value: str) -> None:
    cleaned = normalize_myanmar_phone(value or "")
    if not MYANMAR_PHONE_PATTERN.match(cleaned):
        raise ValidationError(
            _(
                "Phone number must be a valid Myanmar mobile number "
                "(e.g., 09XXXXXXXXX or +959XXXXXXXXX)."
            )
        )


def validate_myanmar_nrc(value: str) -> None:
    value = normalize_nrc(value)
    match = NRC_PATTERN.match(value or "")
    if not match:
        raise ValidationError(
            _("NRC format must look like 12/ABC(N)123456 or ၁၂/မကန(N)၁၂၃၄၅၆"),
        )

    try:
        state_code = int(match.group("state"))
    except (TypeError, ValueError):
        raise ValidationError(_("Invalid NRC state/region code."))

    if not 1 <= state_code <= 14:
        raise ValidationError(_("NRC state/region code must be between 1 and 14."))


def validate_nrc_document_image(value) -> None:
    if not value:
        return

    suffix = Path(getattr(value, 'name', '')).suffix.lower()
    if suffix not in NRC_IMAGE_EXTENSIONS:
        raise ValidationError(
            _("NRC image must be JPG, JPEG, PNG, or WEBP.")
        )

    file_size = getattr(value, 'size', 0)
    if file_size and file_size > NRC_IMAGE_MAX_BYTES:
        raise ValidationError(
            _("NRC image size must be 5MB or smaller.")
        )
