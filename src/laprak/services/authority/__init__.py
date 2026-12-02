"""Single-authority service runtime owning SQLite event store, CAS, and leases."""

from laprak.services.authority.app import ActiveLease, AuthorityRuntime

__all__ = ["ActiveLease", "AuthorityRuntime"]
