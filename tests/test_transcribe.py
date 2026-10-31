import json
import re

import httpx
import pytest

from falousi.transcribe import API_VERSION, PHRASES, transcribe

BASE_URL = "https://example.openai.azure.com/openai/v1/"
NUMBER_WORDS = re.compile(r"خمس|تلات|تلت|ميتين|مية|الف|ألف|عشر|سبع|تمان|تسع|ستة|اتنين")


def client_returning(requests, payload, status=200):
    def handler(request):
        requests.append(request)
        return httpx.Response(status, json=payload)

    return httpx.Client(transport=httpx.MockTransport(handler))


def test_calls_the_speech_file_api_on_the_same_resource():
    requests = []
    http = client_returning(requests, {"combinedPhrases": [{"text": "لا غلط، 75."}]})
    assert transcribe(http, BASE_URL, "key", b"ogg") == "لا غلط، 75."
    request = requests[0]
    assert request.url.host == "example.cognitiveservices.azure.com"
    assert request.url.path == "/speechtotext/transcriptions:transcribe"
    assert request.url.params["api-version"] == API_VERSION
    assert request.headers["Ocp-Apim-Subscription-Key"] == "key"
    body = request.read()
    assert b"MAI-Transcribe-2" in body
    assert json.dumps(["ar"]).encode() in body


def test_nothing_heard_is_an_empty_string():
    assert transcribe(client_returning([], {"combinedPhrases": []}), BASE_URL, "key", b"ogg") == ""
    assert transcribe(client_returning([], {}), BASE_URL, "key", b"ogg") == ""


def test_http_errors_raise():
    with pytest.raises(httpx.HTTPStatusError):
        transcribe(client_returning([], {}, status=500), BASE_URL, "key", b"ogg")


def test_phrase_list_has_no_number_words():
    assert not [phrase for phrase in PHRASES if NUMBER_WORDS.search(phrase)]
