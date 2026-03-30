# Cooldown Period Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add an optional `cooldown_days` parameter to `get_latest_package_versions` that returns the highest version published before a cutoff date, rather than the absolute latest.

**Architecture:** The feature layers on the existing dispatcher pattern. A new `VersionHistoryEntry` model and `select_cooled_down_version` function handle version selection. New `fetch_*_version_history()` functions in 7 fetcher modules provide version+date lists. The dispatcher gains cooldown logic that calls history fetchers for supported ecosystems and falls back to the existing path for unsupported ones.

**Tech Stack:** Python 3.12+, pydantic, httpx, the project's vendored `Version` parser from `utils/version_parser.py`

**Spec:** `docs/superpowers/specs/2026-03-29-cooldown-period-design.md`

---

## File Map

| Action | File | Responsibility |
|--------|------|----------------|
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/structs.py` | Add `VersionHistoryEntry`, extend `PackageVersionResult` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py` | Add `select_cooled_down_version`, cooldown dispatch logic, `HISTORY_FETCHERS` map |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/npm.py` | Add `fetch_npm_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/pypi.py` | Add `fetch_pypi_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rubygems.py` | Add `fetch_rubygems_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/php.py` | Add `fetch_php_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rust.py` | Add `fetch_rust_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/helm.py` | Add `fetch_helm_chartmuseum_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/nuget.py` | Add `fetch_nuget_version_history` |
| Modify | `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/__init__.py` | Export new history functions |
| Modify | `src/package_version_check_mcp/main.py` | Add `cooldown_days` parameter to tool function |
| Modify | `tests/test_unit.py` | Add `select_cooled_down_version` unit tests |
| Modify | `tests/test_integration_get_latest_package_versions.py` | Add cooldown integration tests |

---

### Task 1: Add `VersionHistoryEntry` to structs and extend `PackageVersionResult`

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/structs.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test for `VersionHistoryEntry` construction**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.structs import VersionHistoryEntry


def test_version_history_entry_construction():
    """Test that VersionHistoryEntry can be constructed with version and published_on."""
    entry = VersionHistoryEntry(version="1.2.3", published_on="2026-03-10T12:00:00Z")
    assert entry.version == "1.2.3"
    assert entry.published_on == "2026-03-10T12:00:00Z"
```

- [ ] **Step 2: Write failing test for `PackageVersionResult` new fields**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.structs import PackageVersionResult, Ecosystem


def test_package_version_result_cooldown_fields_default_none():
    """Test that new cooldown fields default to None for backward compatibility."""
    result = PackageVersionResult(
        ecosystem=Ecosystem.NPM,
        package_name="express",
        latest_version="4.18.2",
    )
    assert result.cooldown_applied is None
    assert result.actual_latest_version is None


def test_package_version_result_cooldown_fields_set():
    """Test that new cooldown fields can be set."""
    result = PackageVersionResult(
        ecosystem=Ecosystem.NPM,
        package_name="express",
        latest_version="4.17.1",
        cooldown_applied=True,
        actual_latest_version="4.18.2",
    )
    assert result.cooldown_applied is True
    assert result.actual_latest_version == "4.18.2"
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_version_history_entry_construction tests/test_unit.py::test_package_version_result_cooldown_fields_default_none tests/test_unit.py::test_package_version_result_cooldown_fields_set -v`
Expected: FAIL — `VersionHistoryEntry` not defined, `cooldown_applied` not a valid field

- [ ] **Step 4: Implement the model changes**

In `src/package_version_check_mcp/get_latest_package_versions_pkg/structs.py`, add `VersionHistoryEntry` after the `PackageVersionRequest` class and extend `PackageVersionResult`:

```python
class VersionHistoryEntry(BaseModel):
    """A single version with its publication date, used for cooldown selection."""

    version: str
    published_on: str  # ISO 8601 date or datetime string
```

Add two fields to `PackageVersionResult`:

```python
    cooldown_applied: Optional[bool] = None
    actual_latest_version: Optional[str] = None
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_version_history_entry_construction tests/test_unit.py::test_package_version_result_cooldown_fields_default_none tests/test_unit.py::test_package_version_result_cooldown_fields_set -v`
Expected: PASS

- [ ] **Step 6: Run full test suite to verify no regressions**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -v`
Expected: All existing tests PASS

- [ ] **Step 7: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/structs.py tests/test_unit.py
git commit -m "add VersionHistoryEntry and cooldown fields to PackageVersionResult"
```

---

### Task 2: Implement `select_cooled_down_version` in the dispatcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing tests for `select_cooled_down_version`**

Add to `tests/test_unit.py`:

```python
from datetime import date

from package_version_check_mcp.get_latest_package_versions_pkg.structs import VersionHistoryEntry
from package_version_check_mcp.get_latest_package_versions_pkg.dispatcher import select_cooled_down_version


def test_select_cooled_down_version_basic():
    """Returns the highest version published on or before the cutoff date."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-01-01T00:00:00Z"),
        VersionHistoryEntry(version="1.1.0", published_on="2026-02-01T00:00:00Z"),
        VersionHistoryEntry(version="1.2.0", published_on="2026-03-01T00:00:00Z"),
        VersionHistoryEntry(version="1.3.0", published_on="2026-03-20T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "1.2.0"


def test_select_cooled_down_version_security_backport():
    """Higher version is preferred over a more recently published lower version."""
    history = [
        VersionHistoryEntry(version="2.0.0", published_on="2026-03-10T00:00:00Z"),
        VersionHistoryEntry(version="1.9.1", published_on="2026-03-14T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "2.0.0"


def test_select_cooled_down_version_no_versions_before_cutoff():
    """Returns None when all versions are after the cutoff."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-03-20T00:00:00Z"),
        VersionHistoryEntry(version="1.1.0", published_on="2026-03-25T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is None


def test_select_cooled_down_version_all_before_cutoff():
    """Returns the highest version when all are before the cutoff."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-01-01T00:00:00Z"),
        VersionHistoryEntry(version="2.0.0", published_on="2026-02-01T00:00:00Z"),
        VersionHistoryEntry(version="1.5.0", published_on="2026-01-15T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "2.0.0"


def test_select_cooled_down_version_single_entry():
    """Returns the single version when it is before the cutoff."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-01-01T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "1.0.0"


def test_select_cooled_down_version_empty_history():
    """Returns None for empty history."""
    result = select_cooled_down_version([], date(2026, 3, 15))
    assert result is None


def test_select_cooled_down_version_date_only_format():
    """Handles published_on as date-only string (no time component)."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-01-01"),
        VersionHistoryEntry(version="1.1.0", published_on="2026-03-10"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "1.1.0"


def test_select_cooled_down_version_exact_cutoff_date():
    """A version published exactly on the cutoff date is included."""
    history = [
        VersionHistoryEntry(version="1.0.0", published_on="2026-03-15T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "1.0.0"


def test_select_cooled_down_version_unparseable_version_skipped():
    """Versions that can't be parsed are skipped, not an error."""
    history = [
        VersionHistoryEntry(version="invalid-version", published_on="2026-01-01T00:00:00Z"),
        VersionHistoryEntry(version="1.0.0", published_on="2026-02-01T00:00:00Z"),
    ]
    result = select_cooled_down_version(history, date(2026, 3, 15))
    assert result is not None
    assert result.version == "1.0.0"
```

- [ ] **Step 2: Run tests to verify they fail**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -k "select_cooled_down" -v`
Expected: FAIL — `select_cooled_down_version` not defined

- [ ] **Step 3: Implement `select_cooled_down_version`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py`:

```python
from datetime import date, datetime
from typing import Optional

from .structs import VersionHistoryEntry
from ..utils.version_parser import Version, InvalidVersion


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
        # Parse the publication date
        published = _parse_date(entry.published_on)
        if published is None or published > cutoff_date:
            continue

        # Parse the version for comparison
        try:
            parsed = Version(entry.version)
        except InvalidVersion:
            parsed = None

        # Compare against the current best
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
```

- [ ] **Step 4: Run tests to verify they pass**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -k "select_cooled_down" -v`
Expected: All 9 tests PASS

- [ ] **Step 5: Run full unit test suite for regressions**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -v`
Expected: All tests PASS

- [ ] **Step 6: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py tests/test_unit.py
git commit -m "add select_cooled_down_version algorithm"
```

---

### Task 3: Add NPM version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/npm.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
import httpx
import pytest
from pytest_mock import MockerFixture

from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.npm import fetch_npm_version_history


async def test_fetch_npm_version_history(mocker: MockerFixture):
    """Test that NPM version history is correctly extracted from registry data."""
    mock_response_data = {
        "dist-tags": {"latest": "1.3.0"},
        "time": {
            "created": "2026-01-01T00:00:00.000Z",
            "modified": "2026-03-20T00:00:00.000Z",
            "1.0.0": "2026-01-01T12:00:00.000Z",
            "1.1.0": "2026-02-01T12:00:00.000Z",
            "1.2.0-beta.1": "2026-02-15T12:00:00.000Z",
            "1.2.0": "2026-03-01T12:00:00.000Z",
            "1.3.0": "2026-03-20T12:00:00.000Z",
        },
        "versions": {
            "1.0.0": {},
            "1.1.0": {},
            "1.2.0-beta.1": {},
            "1.2.0": {},
            "1.3.0": {},
        },
    }

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.npm.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_npm_version_history("test-package")

    # Should include version entries (not "created" or "modified" keys)
    versions = {e.version for e in result}
    assert versions == {"1.0.0", "1.1.0", "1.2.0-beta.1", "1.2.0", "1.3.0"}

    # Verify dates are preserved
    by_version = {e.version: e for e in result}
    assert by_version["1.0.0"].published_on == "2026-01-01T12:00:00.000Z"
    assert by_version["1.3.0"].published_on == "2026-03-20T12:00:00.000Z"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_npm_version_history -v`
Expected: FAIL — `fetch_npm_version_history` not defined

- [ ] **Step 3: Implement `fetch_npm_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/npm.py`:

```python
from ..structs import VersionHistoryEntry

# Non-version keys in NPM's "time" object
_NPM_TIME_META_KEYS = {"created", "modified"}


async def fetch_npm_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from the NPM registry.

    Args:
        package_name: The name of the NPM package

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps
    """
    url = f"https://registry.npmjs.org/{package_name}"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

        entries = []
        time_data = data.get("time", {})
        for version, timestamp in time_data.items():
            if version in _NPM_TIME_META_KEYS:
                continue
            entries.append(VersionHistoryEntry(version=version, published_on=timestamp))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_npm_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/npm.py tests/test_unit.py
git commit -m "add NPM version history fetcher"
```

---

### Task 4: Add PyPI version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/pypi.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.pypi import fetch_pypi_version_history


async def test_fetch_pypi_version_history(mocker: MockerFixture):
    """Test that PyPI version history is correctly extracted from registry data."""
    mock_response_data = {
        "info": {"version": "1.3.0"},
        "releases": {
            "1.0.0": [{"upload_time_iso_8601": "2026-01-01T12:00:00.000000Z"}],
            "1.1.0": [{"upload_time_iso_8601": "2026-02-01T12:00:00.000000Z"}],
            "1.2.0rc1": [{"upload_time_iso_8601": "2026-02-15T12:00:00.000000Z"}],
            "1.2.0": [{"upload_time_iso_8601": "2026-03-01T12:00:00.000000Z"}],
            "1.3.0": [{"upload_time_iso_8601": "2026-03-20T12:00:00.000000Z"}],
            "0.9.0": [],  # No files — should be skipped
        },
    }

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.pypi.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_pypi_version_history("test-package")

    versions = {e.version for e in result}
    assert versions == {"1.0.0", "1.1.0", "1.2.0rc1", "1.2.0", "1.3.0"}
    assert "0.9.0" not in versions  # No upload time available

    by_version = {e.version: e for e in result}
    assert by_version["1.0.0"].published_on == "2026-01-01T12:00:00.000000Z"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_pypi_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_pypi_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/pypi.py`:

```python
from ..structs import VersionHistoryEntry


async def fetch_pypi_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from PyPI.

    Args:
        package_name: The name of the PyPI package

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
        Versions with no release files (and thus no upload time) are excluded.
    """
    url = f"https://pypi.org/pypi/{package_name}/json"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

        entries = []
        releases = data.get("releases", {})
        for version, files in releases.items():
            if not files:
                continue
            upload_time = files[0].get("upload_time_iso_8601")
            if upload_time:
                entries.append(VersionHistoryEntry(version=version, published_on=upload_time))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_pypi_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/pypi.py tests/test_unit.py
git commit -m "add PyPI version history fetcher"
```

---

### Task 5: Add RubyGems version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rubygems.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.rubygems import fetch_rubygems_version_history


async def test_fetch_rubygems_version_history(mocker: MockerFixture):
    """Test that RubyGems version history is correctly extracted."""
    mock_response_data = [
        {"number": "2.0.0", "prerelease": False, "created_at": "2026-03-20T12:00:00.000Z"},
        {"number": "2.0.0.rc1", "prerelease": True, "created_at": "2026-03-10T12:00:00.000Z"},
        {"number": "1.5.0", "prerelease": False, "created_at": "2026-02-01T12:00:00.000Z"},
        {"number": "1.0.0", "prerelease": False, "created_at": "2026-01-01T12:00:00.000Z"},
    ]

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.rubygems.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_rubygems_version_history("test-gem")

    # Should include all versions (including prereleases — filtering is done by select_cooled_down_version)
    versions = {e.version for e in result}
    assert versions == {"2.0.0", "2.0.0.rc1", "1.5.0", "1.0.0"}

    by_version = {e.version: e for e in result}
    assert by_version["2.0.0"].published_on == "2026-03-20T12:00:00.000Z"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_rubygems_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_rubygems_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rubygems.py`:

```python
from ..structs import VersionHistoryEntry


async def fetch_rubygems_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from RubyGems.

    Args:
        package_name: The name of the RubyGems package

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
    """
    url = f"https://rubygems.org/api/v1/versions/{package_name}.json"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        versions = response.json()

        entries = []
        for v in versions:
            created_at = v.get("created_at")
            number = v.get("number")
            if number and created_at:
                entries.append(VersionHistoryEntry(version=number, published_on=created_at))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_rubygems_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rubygems.py tests/test_unit.py
git commit -m "add RubyGems version history fetcher"
```

---

### Task 6: Add PHP/Packagist version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/php.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.php import fetch_php_version_history


async def test_fetch_php_version_history(mocker: MockerFixture):
    """Test that PHP version history is correctly extracted from Packagist v2 API."""
    mock_response_data = {
        "packages": {
            "vendor/package": [
                {"version": "2.0.0", "time": "2026-03-20T12:00:00+00:00"},
                {"version": "2.0.0-beta.1", "time": "2026-03-10T12:00:00+00:00"},
                {"version": "1.5.0", "time": "2026-02-01T12:00:00+00:00"},
                {"version": "1.0.0", "time": "2026-01-01T12:00:00+00:00"},
            ]
        }
    }

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.php.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_php_version_history("vendor/package")

    versions = {e.version for e in result}
    assert versions == {"2.0.0", "2.0.0-beta.1", "1.5.0", "1.0.0"}

    by_version = {e.version: e for e in result}
    assert by_version["1.0.0"].published_on == "2026-01-01T12:00:00+00:00"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_php_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_php_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/php.py`:

```python
from ..structs import VersionHistoryEntry


async def fetch_php_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from Packagist.

    Uses the Packagist v2 API. The v2 API returns versions in a minified/delta
    format where the first entry has full data and subsequent entries only have
    changed fields. We expand each record by carrying forward unchanged fields.

    Args:
        package_name: The package name in 'vendor/package' format

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
    """
    if "/" not in package_name:
        raise ValueError(
            f"Invalid PHP package name '{package_name}'. "
            "Expected format: 'vendor/package' (e.g., 'monolog/monolog')"
        )

    url = f"https://repo.packagist.org/p2/{package_name}.json"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(
            url,
            headers={"User-Agent": "package-version-check-mcp/1.0"},
        )
        response.raise_for_status()
        data = response.json()

        packages = data.get("packages", {})
        versions_list = packages.get(package_name, [])

        entries = []
        current_record = {}

        for version_data in versions_list:
            current_record = {**current_record, **version_data}
            version = current_record.get("version")
            time = current_record.get("time")
            if version and time:
                entries.append(VersionHistoryEntry(version=version, published_on=time))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_php_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/php.py tests/test_unit.py
git commit -m "add PHP/Packagist version history fetcher"
```

---

### Task 7: Add Rust/Crates.io version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rust.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.rust import fetch_rust_version_history


async def test_fetch_rust_version_history(mocker: MockerFixture):
    """Test that Rust version history is correctly extracted from crates.io."""
    mock_response_data = {
        "versions": [
            {"num": "2.0.0", "created_at": "2026-03-20T12:00:00.000000+00:00"},
            {"num": "2.0.0-rc.1", "created_at": "2026-03-10T12:00:00.000000+00:00"},
            {"num": "1.5.0", "created_at": "2026-02-01T12:00:00.000000+00:00"},
            {"num": "1.0.0", "created_at": "2026-01-01T12:00:00.000000+00:00"},
        ]
    }

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.rust.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_rust_version_history("test-crate")

    versions = {e.version for e in result}
    assert versions == {"2.0.0", "2.0.0-rc.1", "1.5.0", "1.0.0"}

    by_version = {e.version: e for e in result}
    assert by_version["1.0.0"].published_on == "2026-01-01T12:00:00.000000+00:00"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_rust_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_rust_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rust.py`:

```python
from ..structs import VersionHistoryEntry


async def fetch_rust_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from crates.io.

    Args:
        package_name: The name of the Rust crate

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
    """
    url = f"https://crates.io/api/v1/crates/{package_name}"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(url)
        response.raise_for_status()
        data = response.json()

        entries = []
        for version_data in data.get("versions", []):
            num = version_data.get("num")
            created_at = version_data.get("created_at")
            if num and created_at:
                entries.append(VersionHistoryEntry(version=num, published_on=created_at))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_rust_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/rust.py tests/test_unit.py
git commit -m "add Rust/crates.io version history fetcher"
```

---

### Task 8: Add Helm ChartMuseum version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/helm.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.helm import fetch_helm_chartmuseum_version_history


async def test_fetch_helm_chartmuseum_version_history(mocker: MockerFixture):
    """Test that Helm ChartMuseum version history is correctly extracted."""
    # Mock _extract_helm_chart_versions_memory_efficient to return chart data directly
    chart_versions = [
        {"name": "nginx", "version": "2.0.0", "created": "2026-03-20T12:00:00.000Z", "deprecated": False},
        {"name": "nginx", "version": "2.0.0-rc.1", "created": "2026-03-10T12:00:00.000Z", "deprecated": False},
        {"name": "nginx", "version": "1.5.0", "created": "2026-02-01T12:00:00.000Z", "deprecated": False},
        {"name": "nginx", "version": "1.0.0", "created": "2026-01-01T12:00:00.000Z", "deprecated": True},
        {"name": "nginx", "version": "0.9.0", "deprecated": False},  # No created date
    ]

    mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.fetchers.helm._extract_helm_chart_versions_memory_efficient",
        return_value=chart_versions,
    )

    # Mock the httpx streaming download
    mock_response = mocker.AsyncMock()
    mock_response.raise_for_status = mocker.Mock()
    mock_response.aiter_bytes = mocker.Mock(return_value=iter([b"fake yaml content"]))

    mock_stream_context = mocker.AsyncMock()
    mock_stream_context.__aenter__ = mocker.AsyncMock(return_value=mock_response)
    mock_stream_context.__aexit__ = mocker.AsyncMock(return_value=False)

    mock_client = mocker.AsyncMock()
    mock_client.stream.return_value = mock_stream_context
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.helm.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_helm_chartmuseum_version_history("https://charts.example.com/repo", "nginx")

    # Should include all versions that have a created date (including deprecated ones —
    # the select_cooled_down_version function handles version filtering)
    versions = {e.version for e in result}
    assert "2.0.0" in versions
    assert "2.0.0-rc.1" in versions
    assert "1.5.0" in versions
    assert "1.0.0" in versions
    assert "0.9.0" not in versions  # No created date

    by_version = {e.version: e for e in result}
    assert by_version["2.0.0"].published_on == "2026-03-20T12:00:00.000Z"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_helm_chartmuseum_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_helm_chartmuseum_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/helm.py`:

```python
from ..structs import VersionHistoryEntry


async def fetch_helm_chartmuseum_version_history(
    registry_url: str, chart_name: str
) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from a ChartMuseum registry.

    Uses the same streaming YAML parser as fetch_helm_chartmuseum_version.

    Args:
        registry_url: The base URL of the ChartMuseum registry
        chart_name: The name of the chart

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
        Versions without a 'created' field are excluded.
    """
    index_url = f"{registry_url}/index.yaml"

    temp_file = None
    try:
        async with httpx.AsyncClient(timeout=60.0, follow_redirects=True) as client:
            async with client.stream('GET', index_url) as response:
                response.raise_for_status()

                temp_file = tempfile.NamedTemporaryFile(mode='wb', suffix='.yaml', delete=False)
                async for chunk in response.aiter_bytes(chunk_size=8192):
                    temp_file.write(chunk)
                temp_file.close()

        chart_versions = await asyncio.to_thread(
            _extract_helm_chart_versions_memory_efficient, temp_file.name, chart_name
        )

        entries = []
        for version_entry in chart_versions:
            version = version_entry.get("version")
            created = version_entry.get("created")
            if version and created:
                entries.append(VersionHistoryEntry(version=version, published_on=created))

        return entries
    finally:
        if temp_file:
            try:
                os.unlink(temp_file.name)
            except Exception:
                pass
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_helm_chartmuseum_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/helm.py tests/test_unit.py
git commit -m "add Helm ChartMuseum version history fetcher"
```

---

### Task 9: Add NuGet version history fetcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/nuget.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Write failing test**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.fetchers.nuget import fetch_nuget_version_history


async def test_fetch_nuget_version_history(mocker: MockerFixture):
    """Test that NuGet version history is correctly extracted."""
    mock_response_data = {
        "items": [
            {
                "items": [
                    {"catalogEntry": {"version": "1.0.0", "published": "2026-01-01T00:00:00+00:00"}},
                    {"catalogEntry": {"version": "1.1.0", "published": "2026-02-01T00:00:00+00:00"}},
                    {"catalogEntry": {"version": "2.0.0-rc.1", "published": "2026-02-15T00:00:00+00:00"}},
                    {"catalogEntry": {"version": "2.0.0", "published": "2026-03-01T00:00:00+00:00"}},
                    {"catalogEntry": {"version": "0.1.0", "published": "1900-01-01T00:00:00+00:00"}},
                ]
            }
        ]
    }

    mock_response = mocker.Mock()
    mock_response.json.return_value = mock_response_data
    mock_response.raise_for_status = mocker.Mock()

    mock_client = mocker.AsyncMock()
    mock_client.get.return_value = mock_response
    mock_client.__aenter__ = mocker.AsyncMock(return_value=mock_client)
    mock_client.__aexit__ = mocker.AsyncMock(return_value=False)
    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.fetchers.nuget.httpx.AsyncClient", return_value=mock_client)

    result = await fetch_nuget_version_history("TestPackage")

    # Should include all versions with valid dates (filtering out 1900-01-01 placeholders)
    versions = {e.version for e in result}
    assert versions == {"1.0.0", "1.1.0", "2.0.0-rc.1", "2.0.0"}
    assert "0.1.0" not in versions  # Placeholder date filtered out

    by_version = {e.version: e for e in result}
    assert by_version["1.0.0"].published_on == "2026-01-01T00:00:00+00:00"
```

- [ ] **Step 2: Run test to verify it fails**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_nuget_version_history -v`
Expected: FAIL

- [ ] **Step 3: Implement `fetch_nuget_version_history`**

Add to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/nuget.py`:

```python
from ..structs import VersionHistoryEntry

_NUGET_PLACEHOLDER_DATE = "1900-01-01T00:00:00+00:00"


async def fetch_nuget_version_history(package_name: str) -> list[VersionHistoryEntry]:
    """Fetch version history with publication dates from NuGet.

    Args:
        package_name: The name of the NuGet package

    Returns:
        List of VersionHistoryEntry with version strings and ISO 8601 timestamps.
        Entries with the NuGet placeholder date (1900-01-01) are excluded.
    """
    registrations_url = "https://api.nuget.org/v3/registration5-semver1/"
    package_url = f"{registrations_url}{package_name.lower()}/index.json"

    async with httpx.AsyncClient(timeout=10.0) as client:
        response = await client.get(package_url)
        response.raise_for_status()
        package_data = response.json()

        entries = []
        items = package_data.get("items", [])
        for page in items:
            page_items = page.get("items", [])
            for item in page_items:
                catalog_entry = item.get("catalogEntry", {})
                version_str = catalog_entry.get("version")
                published = catalog_entry.get("published")

                if version_str and published and published != _NUGET_PLACEHOLDER_DATE:
                    entries.append(VersionHistoryEntry(version=version_str, published_on=published))

        return entries
```

- [ ] **Step 4: Run test to verify it passes**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py::test_fetch_nuget_version_history -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/nuget.py tests/test_unit.py
git commit -m "add NuGet version history fetcher"
```

---

### Task 10: Export history functions from fetchers `__init__.py`

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/__init__.py`

- [ ] **Step 1: Update `__init__.py` with new exports**

Add the history function imports and exports to `src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/__init__.py`:

```python
"""Package version fetchers initialization."""

from .dart import fetch_dart_version
from .docker import fetch_docker_version
from .go import fetch_go_version
from .helm import fetch_helm_chart_version, fetch_helm_chartmuseum_version_history
from .maven import fetch_maven_gradle_version
from .npm import fetch_npm_version, fetch_npm_version_history
from .nuget import fetch_nuget_version, fetch_nuget_version_history
from .php import fetch_php_version, fetch_php_version_history
from .pypi import fetch_pypi_version, fetch_pypi_version_history
from .rubygems import fetch_rubygems_version, fetch_rubygems_version_history
from .rust import fetch_rust_version, fetch_rust_version_history
from .swift import fetch_swift_version
from .terraform import fetch_terraform_provider_version, fetch_terraform_module_version

__all__ = [
    "fetch_npm_version",
    "fetch_npm_version_history",
    "fetch_pypi_version",
    "fetch_pypi_version_history",
    "fetch_nuget_version",
    "fetch_nuget_version_history",
    "fetch_maven_gradle_version",
    "fetch_docker_version",
    "fetch_helm_chart_version",
    "fetch_helm_chartmuseum_version_history",
    "fetch_terraform_provider_version",
    "fetch_terraform_module_version",
    "fetch_go_version",
    "fetch_php_version",
    "fetch_php_version_history",
    "fetch_rubygems_version",
    "fetch_rubygems_version_history",
    "fetch_rust_version",
    "fetch_rust_version_history",
    "fetch_swift_version",
    "fetch_dart_version",
]
```

- [ ] **Step 2: Verify imports work**

Run: `.poetry/bin/poetry run python -c "from package_version_check_mcp.get_latest_package_versions_pkg.fetchers import fetch_npm_version_history, fetch_pypi_version_history, fetch_rubygems_version_history, fetch_php_version_history, fetch_rust_version_history, fetch_helm_chartmuseum_version_history, fetch_nuget_version_history; print('OK')"`
Expected: prints "OK"

- [ ] **Step 3: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/fetchers/__init__.py
git commit -m "export history fetcher functions from fetchers package"
```

---

### Task 11: Wire cooldown logic into the dispatcher

**Files:**
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py`
- Modify: `src/package_version_check_mcp/get_latest_package_versions_pkg/__init__.py`
- Test: `tests/test_unit.py`

- [ ] **Step 1: Check current `__init__.py` exports**

Read `src/package_version_check_mcp/get_latest_package_versions_pkg/__init__.py` to see how `fetch_package_version` is exported.

- [ ] **Step 2: Write failing tests for dispatcher cooldown behavior**

Add to `tests/test_unit.py`:

```python
from package_version_check_mcp.get_latest_package_versions_pkg.dispatcher import fetch_package_version, _version_cache
from package_version_check_mcp.get_latest_package_versions_pkg.structs import (
    PackageVersionRequest, PackageVersionResult, PackageVersionError, Ecosystem, VersionHistoryEntry,
)


async def test_dispatcher_cooldown_supported_ecosystem(mocker: MockerFixture):
    """Cooldown with a supported ecosystem returns the cooled-down version."""
    request = PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")

    # Mock the regular fetcher to return the "true latest"
    mock_fetch = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_npm_version",
        new_callable=mocker.AsyncMock,
    )
    mock_fetch.return_value = PackageVersionResult(
        ecosystem=Ecosystem.NPM,
        package_name="express",
        latest_version="5.0.0",
        published_on="2026-03-25T00:00:00Z",
    )

    # Mock the history fetcher to return version history
    # Use dates far in the past so the test is date-independent:
    # With a 14-day cooldown, anything published >14 days ago qualifies.
    # We use dates years in the past so this works regardless of when the test runs.
    mock_history = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_npm_version_history",
        new_callable=mocker.AsyncMock,
    )
    mock_history.return_value = [
        VersionHistoryEntry(version="4.0.0", published_on="2020-01-01T00:00:00Z"),
        VersionHistoryEntry(version="4.5.0", published_on="2020-06-15T00:00:00Z"),
        VersionHistoryEntry(version="5.0.0", published_on="9999-01-01T00:00:00Z"),  # Far future — after any cutoff
    ]

    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.CACHE_ENABLED", False)
    _version_cache.clear()

    result = await fetch_package_version(request, cooldown_days=14)

    assert isinstance(result, PackageVersionResult)
    # 5.0.0 is in the far future, so the highest version before cutoff is 4.5.0
    assert result.latest_version == "4.5.0"
    assert result.cooldown_applied is True
    assert result.actual_latest_version == "5.0.0"


async def test_dispatcher_cooldown_unsupported_ecosystem(mocker: MockerFixture):
    """Cooldown with an unsupported ecosystem falls back to latest with cooldown_applied=False."""
    request = PackageVersionRequest(ecosystem=Ecosystem.Go, package_name="github.com/gin-gonic/gin")

    mock_fetch = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_go_version",
        new_callable=mocker.AsyncMock,
    )
    mock_fetch.return_value = PackageVersionResult(
        ecosystem=Ecosystem.Go,
        package_name="github.com/gin-gonic/gin",
        latest_version="v1.10.0",
    )

    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.CACHE_ENABLED", False)
    _version_cache.clear()

    result = await fetch_package_version(request, cooldown_days=14)

    assert isinstance(result, PackageVersionResult)
    assert result.latest_version == "v1.10.0"
    assert result.cooldown_applied is False
    assert result.actual_latest_version is None


async def test_dispatcher_no_cooldown_requested(mocker: MockerFixture):
    """When cooldown_days is None, existing behavior is unchanged."""
    request = PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")

    mock_fetch = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_npm_version",
        new_callable=mocker.AsyncMock,
    )
    mock_fetch.return_value = PackageVersionResult(
        ecosystem=Ecosystem.NPM,
        package_name="express",
        latest_version="5.0.0",
    )

    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.CACHE_ENABLED", False)
    _version_cache.clear()

    result = await fetch_package_version(request, cooldown_days=None)

    assert isinstance(result, PackageVersionResult)
    assert result.latest_version == "5.0.0"
    assert result.cooldown_applied is None
    assert result.actual_latest_version is None


async def test_dispatcher_cooldown_no_version_before_cutoff(mocker: MockerFixture):
    """When no versions exist before cutoff, falls back to latest with cooldown_applied=False."""
    request = PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")

    mock_fetch = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_npm_version",
        new_callable=mocker.AsyncMock,
    )
    mock_fetch.return_value = PackageVersionResult(
        ecosystem=Ecosystem.NPM,
        package_name="express",
        latest_version="5.0.0",
    )

    # All versions are in the far future — none will be before any cutoff
    mock_history = mocker.patch(
        "package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.fetch_npm_version_history",
        new_callable=mocker.AsyncMock,
    )
    mock_history.return_value = [
        VersionHistoryEntry(version="5.0.0", published_on="9999-01-01T00:00:00Z"),
    ]

    mocker.patch("package_version_check_mcp.get_latest_package_versions_pkg.dispatcher.CACHE_ENABLED", False)
    _version_cache.clear()

    result = await fetch_package_version(request, cooldown_days=14)

    assert isinstance(result, PackageVersionResult)
    assert result.latest_version == "5.0.0"
    assert result.cooldown_applied is False
    assert result.actual_latest_version is None
```

- [ ] **Step 3: Run tests to verify they fail**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -k "dispatcher_cooldown" -v`
Expected: FAIL — `fetch_package_version` doesn't accept `cooldown_days`

- [ ] **Step 4: Implement cooldown logic in the dispatcher**

Modify `src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py`:

1. Add imports at the top:

```python
import asyncio
from datetime import date, datetime, timedelta
from typing import Optional, Callable, Awaitable

from .structs import PackageVersionResult, PackageVersionRequest, PackageVersionError, Ecosystem, VersionHistoryEntry
from ..utils.version_parser import Version, InvalidVersion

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
```

2. Add the `HISTORY_FETCHERS` mapping after the cache setup:

```python
# Mapping of ecosystems to their history fetcher functions.
# Only ecosystems whose registry APIs provide version lists with publication dates are included.
HISTORY_FETCHERS: dict[Ecosystem, Callable[[str], Awaitable[list[VersionHistoryEntry]]]] = {
    Ecosystem.NPM: fetch_npm_version_history,
    Ecosystem.PyPI: fetch_pypi_version_history,
    Ecosystem.RubyGems: fetch_rubygems_version_history,
    Ecosystem.PHP: fetch_php_version_history,
    Ecosystem.Rust: fetch_rust_version_history,
    Ecosystem.NuGet: fetch_nuget_version_history,
}
```

Note: Helm ChartMuseum is handled specially because its history function takes `(registry_url, chart_name)` not `(package_name)`. See step 5.

3. Modify `fetch_package_version` to accept `cooldown_days` and implement the cooldown path:

```python
async def fetch_package_version(
        request: PackageVersionRequest,
        cooldown_days: Optional[int] = None,
) -> PackageVersionResult | PackageVersionError:
    """Fetch the latest version of a package from its ecosystem.

    Args:
        request: The package version request
        cooldown_days: Optional number of days for cooldown period.
            When provided, returns the highest version published on or before
            (today - cooldown_days). When None, returns the absolute latest.

    Returns:
        Either a PackageVersionResult on success or PackageVersionError on failure
    """
    cache_key = (request.ecosystem, request.package_name, request.version_hint, cooldown_days)

    if CACHE_ENABLED and cache_key in _version_cache:
        return _version_cache[cache_key]

    try:
        # If cooldown is requested and valid, try the cooldown path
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
```

4. Extract the existing fetcher dispatch into `_fetch_latest`:

```python
async def _fetch_latest(request: PackageVersionRequest) -> PackageVersionResult:
    """Fetch the absolute latest version using the existing ecosystem-specific fetcher."""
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
    else:  # Ecosystem.PyPI:
        return await fetch_pypi_version(request.package_name)
```

5. Add the cooldown dispatch function:

```python
async def _fetch_with_cooldown(
    request: PackageVersionRequest,
    cooldown_days: int,
) -> PackageVersionResult:
    """Fetch a version with cooldown applied.

    For supported ecosystems, fetches version history and the latest version
    concurrently, then selects the highest version on or before the cutoff date.
    For unsupported ecosystems, returns the latest with cooldown_applied=False.
    """
    cutoff_date = date.today() - timedelta(days=cooldown_days)

    # Special handling for Helm ChartMuseum (different function signature)
    history_fetcher = _get_history_fetcher(request)

    if history_fetcher is None:
        # Ecosystem doesn't support cooldown
        result = await _fetch_latest(request)
        result.cooldown_applied = False
        return result

    # Fetch history and latest concurrently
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
    """Get the history fetcher for a request, or None if unsupported.

    Returns a zero-argument async callable that fetches version history.
    This handles the Helm ChartMuseum special case (needs registry_url and chart_name).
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

    fetcher = HISTORY_FETCHERS.get(request.ecosystem)
    if fetcher is None:
        return None

    return lambda: fetcher(request.package_name)
```

- [ ] **Step 5: Run tests to verify they pass**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -k "dispatcher_cooldown" -v`
Expected: All 4 tests PASS

- [ ] **Step 6: Run full unit test suite for regressions**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -v`
Expected: All tests PASS (existing cache tests still work because `cooldown_days` defaults to `None` and the old cache key `(ecosystem, package_name, version_hint)` is now `(ecosystem, package_name, version_hint, None)` — the cache tests need updating)

Note: If the existing cache tests fail because the cache key now includes `cooldown_days`, update the cache key assertion in `test_cache_enabled_logic`:

```python
cache_key = (request.ecosystem, request.package_name, request.version_hint, None)
```

- [ ] **Step 7: Commit**

```bash
git add src/package_version_check_mcp/get_latest_package_versions_pkg/dispatcher.py tests/test_unit.py
git commit -m "wire cooldown logic into dispatcher with HISTORY_FETCHERS map"
```

---

### Task 12: Add `cooldown_days` parameter to the MCP tool function

**Files:**
- Modify: `src/package_version_check_mcp/main.py`

- [ ] **Step 1: Modify `get_latest_package_versions` in `main.py`**

Add `cooldown_days` parameter to the tool function signature and pass it through to `fetch_package_version`:

```python
from typing import Optional

@mcp.tool()
async def get_latest_package_versions(
    packages: list[PackageVersionRequest],
    cooldown_days: Optional[int] = None,
) -> GetLatestVersionsResponse:
```

Update the docstring to document the new parameter:

```
    Args:
        packages: A list of package version requests with:
            ...existing docs...
        cooldown_days: Optional number of days for the cooldown period.
            When provided, returns the highest version that was published at least this many
            days ago, rather than the absolute latest. This gives time for the community to
            flag problems with new releases. Not all ecosystems support cooldown — unsupported
            ecosystems will return the latest version with cooldown_applied=False in the result.

    Returns:
        GetLatestVersionsResponse containing:
            - result: List of successful package version lookups with:
                ...existing docs...
                - cooldown_applied: (optional) True if cooldown was applied, False if requested
                  but not supported for this ecosystem, None if not requested
                - actual_latest_version: (optional) The true latest version when cooldown shifted
                  the result
            ...existing docs...
```

Update the `asyncio.gather` call to pass `cooldown_days`:

```python
    results = await asyncio.gather(
        *[fetch_package_version(req, cooldown_days=cooldown_days) for req in packages],
        return_exceptions=False,
    )
```

- [ ] **Step 2: Run full test suite**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -v`
Expected: All tests PASS

- [ ] **Step 3: Commit**

```bash
git add src/package_version_check_mcp/main.py
git commit -m "add cooldown_days parameter to get_latest_package_versions tool"
```

---

### Task 13: Add integration tests for cooldown with real APIs

**Files:**
- Modify: `tests/test_integration_get_latest_package_versions.py`

- [ ] **Step 1: Write integration tests**

Add to `tests/test_integration_get_latest_package_versions.py`:

```python
async def test_cooldown_with_npm_express(mcp_client: Client):
    """Test cooldown with NPM express package using a large cooldown period.

    With a 90-day cooldown, the returned version should be older than the absolute latest.
    """
    # First get the actual latest without cooldown
    latest_result = await mcp_client.call_tool(
        name="get_latest_package_versions",
        arguments={
            "packages": [
                PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")
            ],
        }
    )
    latest_response = GetLatestVersionsResponse.model_validate(latest_result.structured_content)
    assert len(latest_response.result) == 1
    actual_latest = latest_response.result[0].latest_version
    assert latest_response.result[0].cooldown_applied is None

    # Now get with 90-day cooldown
    cooldown_result = await mcp_client.call_tool(
        name="get_latest_package_versions",
        arguments={
            "packages": [
                PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")
            ],
            "cooldown_days": 90,
        }
    )
    cooldown_response = GetLatestVersionsResponse.model_validate(cooldown_result.structured_content)
    assert len(cooldown_response.result) == 1
    pkg = cooldown_response.result[0]
    assert pkg.cooldown_applied is True
    assert pkg.actual_latest_version == actual_latest
    assert Version(pkg.latest_version) <= Version(actual_latest)


async def test_cooldown_with_unsupported_ecosystem(mcp_client: Client):
    """Test cooldown with Go (unsupported) returns latest with cooldown_applied=False."""
    result = await mcp_client.call_tool(
        name="get_latest_package_versions",
        arguments={
            "packages": [
                PackageVersionRequest(ecosystem=Ecosystem.Go, package_name="github.com/gin-gonic/gin")
            ],
            "cooldown_days": 14,
        }
    )
    response = GetLatestVersionsResponse.model_validate(result.structured_content)
    assert len(response.result) == 1
    pkg = response.result[0]
    assert pkg.cooldown_applied is False
    assert pkg.actual_latest_version is None
    assert pkg.latest_version is not None


async def test_cooldown_zero_days_treated_as_no_cooldown(mcp_client: Client):
    """Test that cooldown_days=0 is treated as no cooldown."""
    result = await mcp_client.call_tool(
        name="get_latest_package_versions",
        arguments={
            "packages": [
                PackageVersionRequest(ecosystem=Ecosystem.NPM, package_name="express")
            ],
            "cooldown_days": 0,
        }
    )
    response = GetLatestVersionsResponse.model_validate(result.structured_content)
    assert len(response.result) == 1
    assert response.result[0].cooldown_applied is None
```

- [ ] **Step 2: Run the integration tests**

Run: `.poetry/bin/poetry run pytest tests/test_integration_get_latest_package_versions.py -k "cooldown" -v`
Expected: All 3 tests PASS

- [ ] **Step 3: Commit**

```bash
git add tests/test_integration_get_latest_package_versions.py
git commit -m "add integration tests for cooldown feature with real APIs"
```

---

### Task 14: Run full test suite and verify

- [ ] **Step 1: Run all unit tests**

Run: `.poetry/bin/poetry run pytest tests/test_unit.py -v`
Expected: All tests PASS

- [ ] **Step 2: Run all integration tests**

Run: `.poetry/bin/poetry run pytest tests/test_integration_get_latest_package_versions.py -v`
Expected: All tests PASS (existing tests unchanged, new cooldown tests pass)

- [ ] **Step 3: Commit any remaining fixes**

If any tests needed fixes, commit them.

```bash
git add -A && git commit -m "final cleanup for cooldown feature"
```
