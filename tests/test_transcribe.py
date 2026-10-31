import httpx

from falousi.transcribe import API_VERSION, audio_client, transcribe


def recording_client(requests):
    def handler(request):
        requests.append(request)
        return httpx.Response(200, json={"text": "قهوة بخمسين"})

    return audio_client(
        "https://example.openai.azure.com/openai/v1/",
        "key",
        http_client=httpx.Client(transport=httpx.MockTransport(handler)),
    )


def test_audio_uses_the_deployments_route_not_v1():
    requests = []
    assert transcribe(recording_client(requests), "transcribe", b"ogg", "note.ogg") == "قهوة بخمسين"
    url = requests[0].url
    assert url.host == "example.openai.azure.com"
    assert url.path == "/openai/deployments/transcribe/audio/transcriptions"
    assert url.params["api-version"] == API_VERSION


def test_hint_is_optional():
    requests = []
    client = recording_client(requests)
    transcribe(client, "transcribe", b"ogg", "note.ogg", hint=True)
    transcribe(client, "transcribe", b"ogg", "note.ogg", hint=False)
    assert b'name="prompt"' in requests[0].read()
    assert b'name="prompt"' not in requests[1].read()
