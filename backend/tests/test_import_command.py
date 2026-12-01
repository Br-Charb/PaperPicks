"""Command orchestration without API calls or database writes."""

import json
from unittest.mock import MagicMock

import pytest

from app.cli import import_props


@pytest.fixture
def command(monkeypatch):
    session = MagicMock()
    session.__enter__.return_value.scalars.return_value = []
    monkeypatch.setattr(import_props, "SessionLocal", lambda: session)
    client = MagicMock()
    client.fetch.return_value = ({"success": True, "data": []}, {"requests": 2})
    monkeypatch.setattr(import_props, "SportsGameOddsClient", lambda key: client)
    importer = MagicMock(return_value={"props_created": 0})
    monkeypatch.setattr(import_props, "import_events", importer)
    return importer


def test_preview_does_not_write(command, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["import_props"])
    import_props.main()
    assert json.loads(capsys.readouterr().out)["mode"] == "preview"
    command.assert_not_called()


def test_apply_calls_importer(command, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["import_props", "--apply"])
    import_props.main()
    assert json.loads(capsys.readouterr().out)["database"] == {"props_created": 0}
    command.assert_called_once()


def test_invalid_response_prevents_apply(command, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["import_props", "--apply"])
    monkeypatch.setattr(
        import_props,
        "parse_response",
        lambda payload: ([], [{"reason": "Malformed event"}]),
    )
    with pytest.raises(SystemExit) as exc:
        import_props.main()
    assert exc.value.code == 1
    assert "no changes applied" in capsys.readouterr().err
    command.assert_not_called()
