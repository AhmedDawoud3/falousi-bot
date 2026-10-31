import os
import shutil
import socket
import subprocess
import time

import pytest
from azure.data.tables import TableServiceClient
from helpers import Bot

from falousi.store import Store

AZURITE_VERSION = "3.37.0"
# Azurite's published development key, the same for everyone. Not a secret.
AZURITE_KEY = "Eby8vdM02xNOcqFlqUwJPLlmEtlCDXJ1OUzFT50uSRZ6IFsuFq2UVErCz4I6tq/K1SZFPTOtr/KBHBeksoGMGw=="
STARTUP_SECONDS = 120


def free_port():
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]


@pytest.fixture(scope="session")
def tables_connection():
    port = free_port()
    azurite = subprocess.Popen(
        [
            shutil.which("npx"),
            "--yes",
            f"--package=azurite@{AZURITE_VERSION}",
            "azurite-table",
            "--inMemoryPersistence",
            "--silent",
            "--skipApiVersionCheck",
            "--tablePort",
            str(port),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    deadline = time.monotonic() + STARTUP_SECONDS
    while True:
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                break
        assert time.monotonic() < deadline, "Azurite did not start"
        time.sleep(0.2)
    yield (
        f"DefaultEndpointsProtocol=http;AccountName=devstoreaccount1;AccountKey={AZURITE_KEY};"
        f"TableEndpoint=http://127.0.0.1:{port}/devstoreaccount1;"
    )
    if os.name == "nt":  # npx runs Azurite as a child process
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(azurite.pid)], check=False, capture_output=True)
    else:
        azurite.terminate()


@pytest.fixture(scope="session")
def service(tables_connection):
    service = TableServiceClient.from_connection_string(tables_connection)
    Store(service).create_tables()
    return service


@pytest.fixture
def store(service):
    store = Store(service)
    yield store
    for table in store.tables.values():
        for row in table.list_entities():
            table.delete_entity(row)


@pytest.fixture
def bot(store):
    return Bot(store)
