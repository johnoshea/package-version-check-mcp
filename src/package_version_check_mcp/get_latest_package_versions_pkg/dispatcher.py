"""Main dispatcher for fetching package versions across different ecosystems."""

import os
from datetime import date, datetime
from typing import Optional

import httpx
from cachetools import TTLCache

from .fetchers import (
    fetch_npm_version,
    fetch_pypi_version,
    fetch_nuget_version,
    fetch_maven_gradle_version,
    fetch_docker_version,
    fetch_helm_chart_version,
    fetch_terraform_provider_version,
    fetch_terraform_module_version,
    fetch_go_version,
    fetch_php_version,
    fetch_rubygems_version,
    fetch_rust_version,
    fetch_swift_version,
    fetch_dart_version,
)
from .structs import PackageVersionResult, PackageVersionRequest, PackageVersionError, Ecosystem, VersionHistoryEntry
from ..utils.version_parser import Version, InvalidVersion

# Cache configuration
# Default: Disabled
CACHE_ENABLED = os.environ.get("PACKAGE_VERSION_CACHE_ENABLED", "false").lower() == "true"
# Default TTL: 1 hour (3600 seconds)
CACHE_TTL = int(os.environ.get("PACKAGE_VERSION_CACHE_TTL_SECONDS", 3600))
# Default Max Size: 64 MB
CACHE_MAX_SIZE_MB = int(os.environ.get("PACKAGE_VERSION_CACHE_MAX_SIZE_MB", 64))
CACHE_MAX_SIZE_BYTES = CACHE_MAX_SIZE_MB * 1024 * 1024


def _get_sizeof(item) -> int:
    """Estimate the size of an item in bytes."""
    # Approximate memory size as 10x JSON size to account for Python object overhead
    if hasattr(item, "model_dump_json"):
        return len(item.model_dump_json()) * 10
    return 1024  # Fallback size for unknown objects


_version_cache = TTLCache(
    maxsize=CACHE_MAX_SIZE_BYTES,
    ttl=CACHE_TTL,
    getsizeof=_get_sizeof
)


async def fetch_package_version(
        request: PackageVersionRequest,
) -> PackageVersionResult | PackageVersionError:
    """Fetch the latest version of a package from its ecosystem.

    Args:
        request: The package version request

    Returns:
        Either a PackageVersionResult on success or PackageVersionError on failure
    """
    cache_key = (request.ecosystem, request.package_name, request.version_hint)

    if CACHE_ENABLED and cache_key in _version_cache:
        return _version_cache[cache_key]

    try:
        if request.ecosystem == Ecosystem.NPM:
            result = await fetch_npm_version(request.package_name)
        elif request.ecosystem == Ecosystem.Docker:
            result = await fetch_docker_version(request.package_name, request.version_hint)
        elif request.ecosystem == Ecosystem.NuGet:
            result = await fetch_nuget_version(request.package_name)
        elif request.ecosystem == Ecosystem.MavenGradle:
            result = await fetch_maven_gradle_version(request.package_name)
        elif request.ecosystem == Ecosystem.Helm:
            result = await fetch_helm_chart_version(request.package_name, request.version_hint)
        elif request.ecosystem == Ecosystem.TerraformProvider:
            result = await fetch_terraform_provider_version(request.package_name)
        elif request.ecosystem == Ecosystem.TerraformModule:
            result = await fetch_terraform_module_version(request.package_name)
        elif request.ecosystem == Ecosystem.Go:
            result = await fetch_go_version(request.package_name)
        elif request.ecosystem == Ecosystem.PHP:
            result = await fetch_php_version(request.package_name)
        elif request.ecosystem == Ecosystem.RubyGems:
            result = await fetch_rubygems_version(request.package_name)
        elif request.ecosystem == Ecosystem.Rust:
            result = await fetch_rust_version(request.package_name)
        elif request.ecosystem == Ecosystem.Swift:
            result = await fetch_swift_version(request.package_name)
        elif request.ecosystem == Ecosystem.Dart:
            result = await fetch_dart_version(request.package_name)
        else:  # Ecosystem.PyPI:
            result = await fetch_pypi_version(request.package_name)

        if CACHE_ENABLED:
            _version_cache[cache_key] = result
        return result

    except httpx.HTTPStatusError as e:
        error_msg = f"HTTP error {e.response.status_code}: {e.response.reason_phrase}"
        if e.response.status_code == 404:
            error_msg = f"Package '{request.package_name}' not found"
        result = PackageVersionError(
            ecosystem=request.ecosystem,
            package_name=request.package_name,
            error=error_msg,
        )
        if CACHE_ENABLED:
            _version_cache[cache_key] = result
        return result
    except Exception as e:
        result = PackageVersionError(
            ecosystem=request.ecosystem,
            package_name=request.package_name,
            error=f"Failed to fetch package version: {str(e)}",
        )
        if CACHE_ENABLED:
            _version_cache[cache_key] = result
        return result


def select_cooled_down_version(
    history: list[VersionHistoryEntry],
    cutoff_date: date,
) -> Optional[VersionHistoryEntry]:
    """Select the highest version published on or before the cutoff date.

    Parses each entry's published_on as an ISO 8601 date or datetime (truncated
    to date). Compares versions using the project's Version parser, falling back
    to string comparison for unparseable versions.

    Args:
        history: List of version history entries with version strings and dates.
        cutoff_date: The latest acceptable publication date (inclusive).

    Returns:
        The VersionHistoryEntry with the highest version on or before the cutoff,
        or None if no versions qualify.
    """
    best: Optional[VersionHistoryEntry] = None
    best_parsed: Optional[Version] = None
    best_str: Optional[str] = None

    for entry in history:
        published = _parse_date(entry.published_on)
        if published is None or published > cutoff_date:
            continue

        try:
            parsed = Version(entry.version)
        except InvalidVersion:
            parsed = None

        if best is None:
            best = entry
            best_parsed = parsed
            best_str = entry.version
        elif parsed is not None and best_parsed is not None:
            if parsed > best_parsed:
                best = entry
                best_parsed = parsed
                best_str = entry.version
        elif parsed is not None:
            # New entry is parseable, old wasn't — prefer parseable
            best = entry
            best_parsed = parsed
            best_str = entry.version
        elif best_parsed is None:
            # Both unparseable — fall back to string comparison
            if entry.version > best_str:
                best = entry
                best_str = entry.version

    return best


def _parse_date(date_str: str) -> Optional[date]:
    """Parse an ISO 8601 date or datetime string to a date object."""
    try:
        return datetime.fromisoformat(date_str.replace("Z", "+00:00")).date()
    except (ValueError, AttributeError):
        return None
