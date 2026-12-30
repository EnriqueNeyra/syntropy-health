"""Whether a port is taken, on Windows: asking a port nobody listens on takes the whole time limit there, so every start of the app waited."""
from __future__ import annotations

import json
import socket
import sys
import time
from pathlib import Path

import pytest

from app.core.ports import nobody_on

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "desktop"))

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="elsewhere a port nobody listens on says so at once")


def _free() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.mark.parametrize("family,address,only", [(socket.AF_INET, "127.0.0.1", None), (socket.AF_INET, "0.0.0.0", None),
                                                 (socket.AF_INET6, "::1", 1), (socket.AF_INET6, "::", 1), (socket.AF_INET6, "::", 0)])
def test_a_program_listening_at_any_address_is_noticed(family, address, only):
    with socket.socket(family, socket.SOCK_STREAM) as s:
        if only is not None:
            s.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, only)
        s.bind((address, 0))
        s.listen()
        port = s.getsockname()[1]
        assert not nobody_on(port)
    assert nobody_on(port)


def test_the_apps_checks_of_a_free_port_take_no_time(tmp_path):
    import syntropy_desktop

    from app.services import door

    port = _free()
    (tmp_path / "desktop.instance").write_text(json.dumps({"port": port, "token": "t"}))
    began = time.perf_counter()
    assert syntropy_desktop.port_free("0.0.0.0", port)
    assert not syntropy_desktop.SingleInstance(tmp_path, lambda: None).signal_existing()
    door._bind("0.0.0.0", port).close()
    assert time.perf_counter() - began < 0.3        # it was more than three seconds
