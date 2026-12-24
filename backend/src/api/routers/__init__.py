from __future__ import annotations

from api.routers import (
    connections,
    explorer,
    notebooks,
    queries,
    system,
    tools,
    transfer,
)

ALL_ROUTERS = [
    system.router,
    connections.router,
    explorer.router,
    queries.router,
    transfer.router,
    notebooks.router,
    tools.router,
]
