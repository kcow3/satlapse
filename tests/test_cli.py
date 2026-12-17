import socket

from satlapse import cli
from satlapse.settings import Settings


def test_busy_port_gives_a_helpful_message(capsys, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        code = cli.serve(Settings(data_dir=tmp_path, port=port), open_browser=False)
    assert code == 1
    assert f"--port {port + 1}" in capsys.readouterr().out


def test_bad_env_port_exits_2(monkeypatch, capsys):
    monkeypatch.setenv("SATLAPSE_PORT", "nope")
    assert cli.main(["--no-browser"]) == 2
    assert "SATLAPSE_PORT" in capsys.readouterr().out
