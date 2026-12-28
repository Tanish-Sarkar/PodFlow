"""Uvicorn event-loop configuration for the async PostgreSQL driver."""

import asyncio
import sys

from uvicorn.loops.auto import auto_loop_factory


def loop_factory() -> asyncio.AbstractEventLoop:
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop()
    return auto_loop_factory()()
