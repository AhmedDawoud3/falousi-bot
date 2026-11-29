import os
import shutil
import socket
import subprocess
import time

import pytest
from azure.data.tables import TableServiceClient
from helpers import Bot

from falousi import trace
from falousi.storage.store import Store

AZURITE_VERSION = "3.37.0"
# Azurite's published development key, the same for everyone. Not a secret.
AZURITE_KEY = (
    "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
)
STARTUP_SECONDS = 120


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


def _listening(port):
    with socket.socket() as probe:
        return probe.connect_ex(("127.0.0.1", port)) == 0


@pytest.fixture(scope="session")
def tables_connection():
    port, blob_port, queue_port = free_port(), free_port(), free_port()
    azurite = subprocess.Popen(
        [
            shutil.which("npx"),
            "--yes",
            f"--package=azurite@{AZURITE_VERSION}",
            "azurite",
            "--inMemoryPersistence",
            "--silent",
            "--skipApiVersionCheck",
            "--tablePort",
            str(port),
            "--blobPort",
            str(blob_port),
            "--queuePort",
            str(queue_port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + STARTUP_SECONDS
    while True:
        if all(_listening(each) for each in (port, blob_port)):
            break
        assert time.monotonic() < deadline, "Azurite did not start"
        time.sleep(0.2)
    yield (
        f"DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey={AZURITE_KEY};"
        f"TableEndpoint=http://127.0.0.1:{port}/devstoreaccount1;BlobEndpoint=http://127.0.0.1:{blob_port}/devstoreaccount1;"
    )
    if os.name == "nt":  # npx runs Azurite as a child process
        subprocess.run(
            ["taskkill", "/F", "/T", "/PID", str(azurite.pid)], check=False, capture_output=True
        )
    else:
        azurite.terminate()
        azurite.wait()  # reap it here, or the next os.wait() in the process (mutmut's) gets an unknown pid


@pytest.fixture(scope="session")
def service(tables_connection):
    service = TableServiceClient.from_connection_string(tables_connection)
    Store(service).create_tables()
    return service


@pytest.fixture
def store(service):
    store = Store(service)
    yield store
    for table in (
        *store.tables.values(),
        service.get_table_client("users"),
        service.get_table_client("friends"),
    ):
        for row in table.list_entities():
            table.delete_entity(row)


@pytest.fixture
def traces(tables_connection, monkeypatch):
    monkeypatch.setenv("TABLES_CONNECTION", tables_connection)
    sink = trace.connect()
    sink.create()
    yield sink
    for row in sink.table.list_entities():
        sink.table.delete_entity(row)
    for blob in sink.container.list_blob_names():
        sink.container.delete_blob(blob)
    for row in sink.cases.list_entities():
        sink.cases.delete_entity(row)


@pytest.fixture
def bot(store):
    return Bot(store)
