import os
from pathlib import Path
import shutil
import subprocess

import pytest

ROOT = Path(__file__).resolve().parents[2]
WEB = ROOT / "scripts/deploy-betty.sh"
SCANNER = ROOT / "scripts/deploy-betty-scanner.sh"


@pytest.mark.parametrize("path", [WEB, SCANNER])
def test_consolidated_deploy_requires_explicit_argument_and_private_network(path):
    text = path.read_text()
    assert '--deploy' in text
    assert 'BASE="/mnt/cache/appdata/homelab-hub"' in text
    assert 'SOURCE_DIR="$BASE/source"' in text
    assert 'NETWORK="homelab-hub-net"' in text
    assert 'docker network create' not in text
    assert '--publish' not in text
    assert '--network host' not in text
    assert '/var/run/docker.sock' not in text
    bash = shutil.which("bash")
    if bash:
        subprocess.run([bash, "-n", str(path)], check=True)


def test_web_mounts_document_store_and_retains_quiesced_backup():
    text = WEB.read_text()
    assert 'CONTAINER="homelab-hub"' in text
    assert 'source=$DOCUMENTS_DIR,target=/documents' in text
    assert 'HLH_DOCUMENTS_DIR=/documents' in text
    assert 'target=/config/folderview-docker.json,readonly' in text
    assert 'docker tag "$IMAGE" homelab-hub:local' in text
    assert text.index('docker stop "$CONTAINER"') < text.index('sqlite3 -init /dev/null -batch -readonly')
    assert text.index('documents.tar.gz') < text.index('docker rename "$CONTAINER" "$PREVIOUS"')
    assert 'PRAGMA integrity_check' in text
    assert 'docker update --restart=no "$PREVIOUS"' in text
    assert 'd["storage"]=="markdown"' in text


def test_scanner_retains_minimum_privilege_and_previous_container():
    text = SCANNER.read_text()
    assert 'CONTAINER="homelab-hub-scanner"' in text
    for flag in ('--cap-drop ALL', '--cap-add NET_RAW', '--read-only', '--tmpfs /tmp',
                 '--security-opt no-new-privileges', 'homelab-hub-scanner:local'):
        assert flag in text
    assert 'docker rename "$CONTAINER" "$PREVIOUS"' in text
    assert 'docker update --restart=no "$PREVIOUS"' in text
    assert 'docker rm' not in text
