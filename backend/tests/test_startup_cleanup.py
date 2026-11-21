"""Release acquired resources even when startup or shutdown fails; no database."""

import asyncio
from unittest.mock import Mock

import pytest

import app.main as main


@pytest.mark.parametrize("failure", ["startup", "shutdown", "none"])
def test_lifespan_releases_acquired_resources(monkeypatch, failure):
    # This unit exercises cleanup after pre-flight; database pre-flight has
    # its own refusal/identity tests and must not connect from this test.
    identity = Mock()
    identity.as_log_extra.return_value = {}
    monkeypatch.setattr(main, "verify_database_at_head", Mock(return_value=identity))
    rag = Mock()
    graph = Mock()
    monkeypatch.setattr(main.RagRuntime, "create", Mock(return_value=rag))
    factory = Mock(return_value=graph)
    if failure == "startup":
        factory.side_effect = RuntimeError("synthetic startup failure")
    if failure == "shutdown":
        graph.close.side_effect = RuntimeError("synthetic shutdown failure")
    monkeypatch.setattr(main.GraphRuntime, "create", factory)

    async def exercise():
        async with main.lifespan(main.create_app()):
            assert failure != "startup"

    if failure == "none":
        asyncio.run(exercise())
    else:
        with pytest.raises(RuntimeError, match="synthetic"):
            asyncio.run(exercise())
    rag.close.assert_called_once()
    if failure != "startup":
        graph.close.assert_called_once()
