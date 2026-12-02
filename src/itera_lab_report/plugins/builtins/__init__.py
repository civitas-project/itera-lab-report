"""Built-in ITERA Informatics course plugins."""

from itera_lab_report.plugins.builtins.computer_networks import (
    CN_MANIFEST,
    CN_PLUGIN_ID,
    NetworkVerificationReport,
    VlsmAllocation,
    computer_networks_template_config,
    handle_cn_plugin,
    verify_vlsm_plan,
)
from itera_lab_report.plugins.builtins.database import (
    DB_MANIFEST,
    DB_PLUGIN_ID,
    SqlVerificationResult,
    analyze_sql_static,
    database_template_config,
    handle_db_plugin,
    verify_sql_in_sandbox,
)
from itera_lab_report.plugins.builtins.object_oriented_programming import (
    OOP_MANIFEST,
    OOP_PLUGIN_ID,
    JavaExecutionResult,
    compile_and_run_java_in_sandbox,
    handle_oop_plugin,
    oop_template_config,
    package_oop_submission,
)

__all__ = [
    "CN_MANIFEST",
    "CN_PLUGIN_ID",
    "DB_MANIFEST",
    "DB_PLUGIN_ID",
    "OOP_MANIFEST",
    "OOP_PLUGIN_ID",
    "JavaExecutionResult",
    "NetworkVerificationReport",
    "SqlVerificationResult",
    "VlsmAllocation",
    "analyze_sql_static",
    "compile_and_run_java_in_sandbox",
    "computer_networks_template_config",
    "database_template_config",
    "oop_template_config",
    "package_oop_submission",
    "register_builtin_plugins",
    "verify_sql_in_sandbox",
    "verify_vlsm_plan",
]

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from itera_lab_report.plugins.registry import PluginRegistry


def register_builtin_plugins(registry: PluginRegistry) -> None:
    """Register all three built-in course plugins onto ``registry`` cleanly."""
    registry.register(CN_MANIFEST, handle_cn_plugin, expected_hash=CN_MANIFEST.plugin_hash)
    registry.register(DB_MANIFEST, handle_db_plugin, expected_hash=DB_MANIFEST.plugin_hash)
    registry.register(OOP_MANIFEST, handle_oop_plugin, expected_hash=OOP_MANIFEST.plugin_hash)
