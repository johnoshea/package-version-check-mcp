# Cooldown Period for Package Version Checks

**Date:** 2026-03-29
**Status:** Draft
**Background:** [Package Managers Need to Cool Down](https://nesbitt.io/2026/03/04/package-managers-need-to-cool-down.html)

## Problem

The MCP server always returns the absolute latest version of a package. This is a security risk: newly published versions haven't had time for the community and security vendors to flag problems. A cooldown period returns the version that was current some number of days ago, giving time for issues to surface.

## Design

### Tool Interface

Add an optional `cooldown_days` parameter to the `get_latest_package_versions` tool:

```python
async def get_latest_package_versions(
    packages: list[PackageVersionRequest],
    cooldown_days: Optional[int] = None,
) -> GetLatestVersionsResponse:
```

This is a per-call parameter, not per-package or server-wide. The calling agent decides the cooldown policy.

### Response Model

Add two optional fields to `PackageVersionResult`:

```python
cooldown_applied: Optional[bool] = None
actual_latest_version: Optional[str] = None
```

Semantics of `cooldown_applied`:
- `True` — cooldown was applied, `latest_version` is the cooled-down version, `actual_latest_version` is the true latest
- `False` — cooldown was requested but this ecosystem doesn't support it; `latest_version` is the true latest
- `None` — no cooldown was requested

`actual_latest_version` is only populated when `cooldown_applied` is `True`.

No changes to `PackageVersionRequest`, `PackageVersionError`, or `GetLatestVersionsResponse`.

### Version Selection Algorithm

Given `cooldown_days`, the cutoff date is `date.today() - timedelta(days=cooldown_days)`.

The algorithm selects the **highest version** (by version ordering) whose publication date is on or before the cutoff date. This is distinct from "most recently published before cutoff" -- a security backport to an older major line should not override a newer major release that was published earlier.

The selection logic lives in a standalone function:

```python
def select_cooled_down_version(
    history: list[VersionHistoryEntry],
    cutoff_date: date,
) -> Optional[VersionHistoryEntry]:
```

Steps:
1. Parse each entry's `published_on` string to a `date` (ISO 8601 date or datetime, truncated to date)
2. Filter to entries where `published_on <= cutoff_date`
3. Parse versions using `packaging.version.Version` (handles both PEP 440 and semver)
4. Return the entry with the highest parsed version
5. Return `None` if no versions exist before the cutoff

### Internal Data Type

```python
class VersionHistoryEntry(BaseModel):
    version: str
    published_on: str  # ISO 8601 date string
```

Used only internally between history fetchers and the dispatcher.

### Fetcher Architecture

New `fetch_*_version_history(package_name) -> list[VersionHistoryEntry]` functions for ecosystems that have both version lists and publication dates. These are separate functions alongside the existing fetchers -- the existing single-version fetchers are unchanged.

#### Supported Ecosystems (cooldown available)

| Ecosystem | History Function | Date Source |
|-----------|-----------------|-------------|
| NPM | `fetch_npm_version_history()` | `data["time"]` mapping |
| PyPI | `fetch_pypi_version_history()` | `releases[version][0]["upload_time_iso_8601"]` |
| RubyGems | `fetch_rubygems_version_history()` | Version entries' `created_at` |
| PHP | `fetch_php_version_history()` | Packagist v2 entries' `time` |
| Rust | `fetch_rust_version_history()` | Version entries' `created_at` |
| Helm (ChartMuseum) | `fetch_helm_chartmuseum_version_history()` | Index entries' `created` |
| NuGet | `fetch_nuget_version_history()` | `catalogEntry.published` (filtering 1900-01-01 placeholders) |

#### Unsupported Ecosystems (fallback to latest)

| Ecosystem | Reason |
|-----------|--------|
| Go | `/@latest` endpoint returns only single version |
| Dart | API only exposes `latest` field |
| Swift | GitHub API fetches only latest tag |
| Docker | Tags have no publication dates |
| Helm OCI | OCI registry tags have no publication dates |
| Terraform Provider | No reliable dates in versions endpoint |
| Terraform Module | No reliable dates in versions endpoint |
| Maven/Gradle | `maven-metadata.xml` has versions but no dates |

For unsupported ecosystems, the dispatcher returns the regular latest version with `cooldown_applied=False`.

### Dispatcher Flow

When `cooldown_days` is provided:

1. Calculate `cutoff_date = date.today() - timedelta(days=cooldown_days)`
2. Look up ecosystem in a `HISTORY_FETCHERS` dict mapping `Ecosystem -> history_fn`
3. If ecosystem is supported:
   a. Call the history function and the regular fetcher concurrently
   b. Run `select_cooled_down_version(history, cutoff_date)`
   c. If a cooled-down version is found: return it with `cooldown_applied=True` and `actual_latest_version` from the regular fetcher
   d. If no version before cutoff (or empty history): fall back to the regular fetcher with `cooldown_applied=False`
4. If ecosystem is unsupported: call the regular fetcher, set `cooldown_applied=False`

When `cooldown_days` is `None`: existing behavior, `cooldown_applied=None`.

### Caching

The existing TTL cache key gains `cooldown_days` as an additional component:

```python
cache_key = (request.ecosystem, request.package_name, request.version_hint, cooldown_days)
```

### Version Comparison

Use `packaging.version.Version` as the primary parser. It handles PEP 440 (PyPI) and most semver strings. If a version string fails to parse, fall back to string comparison for that entry rather than failing the request.

### Error Handling

- History fetcher HTTP errors: caught by the existing `try/except` in the dispatcher, returns `PackageVersionError`
- Invalid `cooldown_days` (negative or zero): treated as no cooldown
- Version parsing failures: fall back to string comparison
- Empty history: set `cooldown_applied=False`, return regular latest version

No new error types or exception classes.

## Testing

### Unit Tests

**`select_cooled_down_version`:**
- Returns highest version before cutoff
- Security backport scenario: higher version preferred over more recently published lower version
- No versions before cutoff: returns `None`
- All versions before cutoff: returns the highest
- Single version before cutoff: returns it

**Each history fetcher:**
- Mock HTTP response with realistic registry data containing multiple versions with dates
- Verify returned `list[VersionHistoryEntry]` is correct

### Integration Tests (Dispatcher)

- Cooldown with supported ecosystem: `cooldown_applied=True`, `actual_latest_version` populated
- Cooldown with unsupported ecosystem: `cooldown_applied=False`, `latest_version` is current latest
- No cooldown: existing behavior, `cooldown_applied=None`

### Integration Tests (Real APIs)

- Well-known package (e.g., `express` on NPM) with large cooldown (90 days): returned version is older than true latest

## Scope Exclusions

- No cooldown support for `get_github_action_versions_and_args` or `get_latest_tool_versions` (can be added later)
- No cooldown for Maven/Gradle (no dates in metadata API; could explore Maven Central Search API later)
- No new MCP protocol tests (existing transport tests cover the layer)
