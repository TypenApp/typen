"""
Authenticated Local IPC package connecting `TypenDaemon` and the
out-of-process Desktop Customisation UI (`typen-settings`).
"""

from typen.ipc.client import LocalIPCClient
from typen.ipc.protocol import (
    IPC_PROTOCOL_VERSION,
    IPCAuthenticationError,
    IPCConnectionError,
    IPCError,
    IPCRequest,
    IPCResponse,
)
from typen.ipc.server import AVAILABLE_DOMAIN_PACK_METADATA, LocalIPCServer

__all__ = [
    "AVAILABLE_DOMAIN_PACK_METADATA",
    "IPC_PROTOCOL_VERSION",
    "IPCAuthenticationError",
    "IPCConnectionError",
    "IPCError",
    "IPCRequest",
    "IPCResponse",
    "LocalIPCClient",
    "LocalIPCServer",
]
