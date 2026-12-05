"""DNS diagnostics package."""

from isp_diagnostic.diagnostics.dns.models import (
    DnsQueryRecord,
    DnsResolutionStatus,
    ResolverSummary,
    ResolverTarget,
)
from isp_diagnostic.diagnostics.dns.probe import DnsComparisonTest, default_dns_resolvers
from isp_diagnostic.diagnostics.dns.resolver import (
    inspect_system_resolvers,
    query_dns_record,
    validate_dns_domain,
)

__all__ = [
    "DnsComparisonTest",
    "DnsQueryRecord",
    "DnsResolutionStatus",
    "ResolverSummary",
    "ResolverTarget",
    "default_dns_resolvers",
    "inspect_system_resolvers",
    "query_dns_record",
    "validate_dns_domain",
]
