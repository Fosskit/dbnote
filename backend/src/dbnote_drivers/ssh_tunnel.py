from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from typing import AsyncIterator

from dbnote_types import ConnectionConfig, DriverKind

_DEFAULT_PORTS: dict[DriverKind, int] = {
    "sqlite": 0,
    "mariadb": 3306,
    "mysql": 3306,
    "postgres": 5432,
    "sqlserver": 1433,
    "clickhouse": 8123,
    "redis": 6379,
}


@asynccontextmanager
async def maybe_ssh_tunnel(config: ConnectionConfig) -> AsyncIterator[ConnectionConfig]:
    """Opens an SSH port-forwarding tunnel when config.ssh.enabled is True."""
    ssh = config.ssh
    if not ssh or not ssh.enabled or config.driver == "sqlite":
        yield config
        return

    try:
        from sshtunnel import SSHTunnelForwarder
    except ImportError as exc:
        raise RuntimeError("SSH tunnel requires 'sshtunnel' and 'paramiko'. Run pip install -e .") from exc

    remote_host = config.host or "127.0.0.1"
    remote_port = config.port or _DEFAULT_PORTS.get(config.driver, 3306)

    kwargs: dict = {
        "ssh_address_or_host": (ssh.host, ssh.port or 22),
        "ssh_username": ssh.username,
        "remote_bind_address": (remote_host, remote_port),
        "local_bind_address": ("127.0.0.1", 0),
    }
    if ssh.auth_method == "key" and ssh.private_key_path:
        kwargs["ssh_pkey"] = ssh.private_key_path
        if ssh.passphrase:
            kwargs["ssh_private_key_password"] = ssh.passphrase
    elif ssh.password:
        kwargs["ssh_password"] = ssh.password

    forwarder = SSHTunnelForwarder(**kwargs)
    await asyncio.to_thread(forwarder.start)
    try:
        tunneled = config.model_copy(
            update={
                "host": "127.0.0.1",
                "port": int(forwarder.local_bind_port),
            }
        )
        yield tunneled
    finally:
        await asyncio.to_thread(forwarder.stop)
