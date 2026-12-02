"""Plugin manifest compatibility, capability broker, and sandboxed isolation runtime."""

from laprak.plugins.isolation import BubblewrapSandboxRunner, validate_sandbox_prereqs
from laprak.plugins.registry import (
    PLUGIN_API_VERSION,
    PluginExecutionResult,
    PluginInvocationContext,
    PluginRegistry,
)

__all__ = [
    "PLUGIN_API_VERSION",
    "BubblewrapSandboxRunner",
    "PluginExecutionResult",
    "PluginInvocationContext",
    "PluginRegistry",
    "validate_sandbox_prereqs",
]
