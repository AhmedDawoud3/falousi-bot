"""Speech to text with MAI-Transcribe-2. Audio stays in memory and is never stored here."""

import json
from urllib.parse import urlsplit

from falousi.net import with_retry

API_URL = "https://{resource}.cognitiveservices.azure.com/speechtotext/transcriptions:transcribe"
API_VERSION = "2025-10-15"
# Words only: biasing toward number words once turned «تلاتين ألف» into «تلتمية ألف» (docs/DECISIONS.md).
PHRASES = [
    "قبضت",
    "أبضت",
    "فاضل كام",
    "امسح اللي فات",
    "لا غلط",
    "معايا دلوقتي",
    "تمن كيلو",
    "ربع كيلو",
    "سندوتش فول",
    "قهوة",
    "أهوة",
    "شاي",
    "بنزين",
    "سندوتش",
    "عصير",
    "شحن عداد",
    "مياه معدنية",
    "شحن موبايل",
    "اشتراك الجيم",
]


def transcribe(http, base_url, api_key, audio, content_type="audio/ogg"):
    """Return the transcript, or an empty string if nothing was heard. HTTP errors raise."""
    media_type = content_type.split(";")[0].strip() or "audio/ogg"
    definition = {
        "locales": ["ar"],
        "enhancedMode": {"enabled": True, "model": "MAI-Transcribe-2"},
        "phraseList": {"phrases": PHRASES},
    }
    response = with_retry(
        lambda: http.post(
            API_URL.format(resource=urlsplit(base_url).hostname.split(".")[0]),
            params={"api-version": API_VERSION},
            headers={"Ocp-Apim-Subscription-Key": api_key},
            files={
                "audio": (f"note.{media_type.rsplit('/', 1)[-1]}", audio, media_type),
                "definition": (None, json.dumps(definition), "application/json"),
            },
            timeout=30,
        )
    )
    return (response.json().get("combinedPhrases") or [{}])[0].get("text", "")
