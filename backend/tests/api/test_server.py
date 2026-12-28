import asyncio

from podflow.api import server


def test_windows_loop_factory_returns_selector_loop(monkeypatch):
    monkeypatch.setattr(server.sys, "platform", "win32")
    loop = server.loop_factory()
    try:
        assert isinstance(loop, asyncio.SelectorEventLoop)
    finally:
        loop.close()
