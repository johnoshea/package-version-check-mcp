"""Main dispatcher for fetching package versions across different ecosystems."""

import asyncio
import os
from datetime import date, datetime, timedelta
from typing import Callable, Optional, Awaitable

import httpx
from cachetools import TTLCache

from .fetchers import (
    fetch_npm_version,
    fetch_npm_version_history,
    fetch_pypi_version,
    fetch_pypi_version_history,
    fetch_nuget_version,
    fetch_nuget_version_history,
    fetch_maven_gradle_version,
    fetch_docker_version,
    fetch_helm_chart_version,
    fetch_helm_chartmuseum_version_history,
    fetch_terraform_provider_version,
    fetch_terraform_module_version,
    fetch_go_version,
    fetch_php_version,
    fetch_php_version_history,
    fetch_rubygems_version,
    fetch_rubygems_version_history,
    fetch_rust_version,
    fetch_rust_version_history,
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

# Ecosystems that support version history fetching for cooldown, mapped by name so that
# module-level patches (e.g. in tests) are picked up at call time rather than at import time.
HISTORY_FETCHER_NAMES: dict[Ecosystem, str] = {
    Ecosystem.NPM: "fetch_npm_version_history",
    Ecosystem.PyPI: "fetch_pypi_version_history",
    Ecosystem.RubyGems: "fetch_rubygems_version_history",
    Ecosystem.PHP: "fetch_php_version_history",
    Ecosystem.Rust: "fetch_rust_version_history",
    Ecosystem.NuGet: "fetch_nuget_version_history",
}


async def fetch_package_version(
        request: PackageVersionRequest,
        cooldown_days: Optional[int] = None,
) -> PackageVersionResult | PackageVersionError:
    """Fetch the latest version of a package from its ecosystem.

    Args:
        request: The package version request
        cooldown_days: If set, return the highest version published at least this
            many days ago. Falls back to latest if the ecosystem doesn't support
            history or no qualifying version exists.

    Returns:
        Either a PackageVersionResult on success or PackageVersionError on failure
    """
    cache_key = (request.ecosystem, request.package_name, request.version_hint, cooldown_days)

    if CACHE_ENABLED and cache_key in _version_cache:
        return _version_cache[cache_key]

    try:
        if cooldown_days is not None and cooldown_days > 0:
            result = await _fetch_with_cooldown(request, cooldown_days)
        else:
            result = await _fetch_latest(request)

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


async def _fetch_latest(request: PackageVersionRequest) -> PackageVersionResult:
    """Dispatch to the appropriate ecosystem fetcher and return the latest version."""
    if request.ecosystem == Ecosystem.NPM:
        return await fetch_npm_version(request.package_name)
    elif request.ecosystem == Ecosystem.Docker:
        return await fetch_docker_version(request.package_name, request.version_hint)
    elif request.ecosystem == Ecosystem.NuGet:
        return await fetch_nuget_version(request.package_name)
    elif request.ecosystem == Ecosystem.MavenGradle:
        return await fetch_maven_gradle_version(request.package_name)
    elif request.ecosystem == Ecosystem.Helm:
        return await fetch_helm_chart_version(request.package_name, request.version_hint)
    elif request.ecosystem == Ecosystem.TerraformProvider:
        return await fetch_terraform_provider_version(request.package_name)
    elif request.ecosystem == Ecosystem.TerraformModule:
        return await fetch_terraform_module_version(request.package_name)
    elif request.ecosystem == Ecosystem.Go:
        return await fetch_go_version(request.package_name)
    elif request.ecosystem == Ecosystem.PHP:
        return await fetch_php_version(request.package_name)
    elif request.ecosystem == Ecosystem.RubyGems:
        return await fetch_rubygems_version(request.package_name)
    elif request.ecosystem == Ecosystem.Rust:
        return await fetch_rust_version(request.package_name)
    elif request.ecosystem == Ecosystem.Swift:
        return await fetch_swift_version(request.package_name)
    elif request.ecosystem == Ecosystem.Dart:
        return await fetch_dart_version(request.package_name)
    else:  # Ecosystem.PyPI
        return await fetch_pypi_version(request.package_name)


async def _fetch_with_cooldown(
    request: PackageVersionRequest,
    cooldown_days: int,
) -> PackageVersionResult:
    """Fetch the highest version published at least cooldown_days ago.

    Falls back to the latest version (with cooldown_applied=False) when the
    ecosystem doesn't support history or no version predates the cutoff.
    """
    cutoff_date = date.today() - timedelta(days=cooldown_days)
    history_fetcher = _get_history_fetcher(request)

    if history_fetcher is None:
        result = await _fetch_latest(request)
        result.cooldown_applied = False
        return result

    history_result, latest_result = await asyncio.gather(
        history_fetcher(),
        _fetch_latest(request),
    )

    cooled = select_cooled_down_version(history_result, cutoff_date)

    if cooled is None:
        latest_result.cooldown_applied = False
        return latest_result

    return PackageVersionResult(
        ecosystem=request.ecosystem,
        package_name=request.package_name,
        latest_version=cooled.version,
        published_on=cooled.published_on,
        cooldown_applied=True,
        actual_latest_version=latest_result.latest_version,
    )


def _get_history_fetcher(
    request: PackageVersionRequest,
) -> Optional[Callable[[], Awaitable[list[VersionHistoryEntry]]]]:
    """Return a zero-argument coroutine that fetches version history, or None if unsupported.

    Function references are resolved at call time via globals() so that test patches
    applied to this module's namespace are picked up correctly.
    """
    from .fetchers.helm import parse_helm_chart_name

    if request.ecosystem == Ecosystem.Helm:
        try:
            registry_type, registry_url, chart_name = parse_helm_chart_name(request.package_name)
        except ValueError:
            return None
        if registry_type != "chartmuseum":
            return None
        return lambda: fetch_helm_chartmuseum_version_history(registry_url, chart_name)

    func_name = HISTORY_FETCHER_NAMES.get(request.ecosystem)
    if func_name is None:
        return None

    package_name = request.package_name
    return lambda: globals()[func_name](package_name)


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
    best_str: str = ""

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
