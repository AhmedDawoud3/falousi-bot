"""Speech to text. Audio stays in memory and is never stored here."""

HINT = (
    "مصاريف باللهجة المصرية بالجنيه: قهوة، فول، بنزين، تاكسي، شحن عداد. "
    "خمستاشر، تمنتاشر، ميتين، تلتمية، خمسميت، ألفين، تلات تلاف. "
    "تمن كيلو، ربع كيلو. فاضل كام، امسح اللي فات، لا غلط، معايا دلوقتي، قبضت."
)


def transcribe(client, deployment, audio, filename, hint=True):
    options = {"prompt": HINT} if hint else {}
    result = client.audio.transcriptions.create(
        model=deployment, file=(filename, audio), language="ar", timeout=30, **options
    )
    return result.text
