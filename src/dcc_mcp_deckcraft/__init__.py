"""Independent DeckCraft adapter; native startup is explicit."""

from .native import NativeSession, SessionConfig

__version__ = "0.1.0.dev0"
__all__ = ["DeckCraftMcpServer", "NativeSession", "SessionConfig"]


def __getattr__(name):
    if name == "DeckCraftMcpServer":
        from .server import DeckCraftMcpServer

        return DeckCraftMcpServer
    raise AttributeError(name)
