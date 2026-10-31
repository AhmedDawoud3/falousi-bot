"""Speech to text. Audio stays in memory and is never stored here."""

import openai

# The /openai/v1/ route answers DeploymentNotFound for audio, though chat works there (docs/DECISIONS.md).
API_VERSION = "2024-10-21"
HINT = (
    "مصاريف باللهجة المصرية بالجنيه: قهوة، فول، بنزين، تاكسي، شحن عداد. "
    "خمستاشر، تمنتاشر، ميتين، تلتمية، خمسميت، ألفين، تلات تلاف. "
    "تمن كيلو، ربع كيلو. فاضل كام، امسح اللي فات، لا غلط، معايا دلوقتي، قبضت."
)


def audio_client(base_url, api_key, http_client=None):
    return openai.AzureOpenAI(
        azure_endpoint=base_url.split("/openai/")[0],
        api_key=api_key,
        api_version=API_VERSION,
        max_retries=1,
        http_client=http_client,
    )


def transcribe(client, deployment, audio, filename, hint=True):
    options = {"prompt": HINT} if hint else {}
    result = client.audio.transcriptions.create(
        model=deployment, file=(filename, audio), language="ar", timeout=30, **options
    )
    return result.text
