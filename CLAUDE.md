# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

MCP (Model Context Protocol) server that provides AI coding agents with up-to-date package version information across 14+ ecosystems (NPM, PyPI, Docker, Helm, Terraform, Go, PHP, Ruby, Rust, Swift, Dart, NuGet, Maven/Gradle) plus GitHub Actions and mise-en-place tools.

## Commands

```bash
# Install dependencies (requires Python 3.12+)
python -m venv .poetry && python -m venv .venv
.poetry/bin/pip install -r requirements-poetry.txt
.poetry/bin/poetry sync --all-extras

# Run all tests
.poetry/bin/poetry run pytest

# Run a specific test file or test
.poetry/bin/poetry run pytest tests/test_unit.py -v
.poetry/bin/poetry run pytest tests/test_integration_get_latest_package_versions.py::test_get_latest_package_versions_success -v

# Run the MCP server
python -m package_version_check_mcp.main              # stdio mode
python -m package_version_check_mcp.main --mode=http   # HTTP mode on port 8000

# Build Docker image
docker build -t package-version-check-mcp .
```

## Architecture

**Entry point:** `src/package_version_check_mcp/main.py` — FastMCP server exposing 4 tools:
- `get_latest_package_versions()` — dispatches to ecosystem-specific fetchers
- `get_github_action_versions_and_args()` — fetches action metadata from GitHub
- `get_supported_tools()` — lists tools from the mise registry
- `get_latest_tool_versions()` — fetches tool versions via mise subprocess

**Dispatcher pattern:** `get_latest_package_versions_pkg/dispatcher.py` routes requests by `Ecosystem` enum to the correct fetcher in `fetchers/`. Each fetcher queries its ecosystem's registry API (async via httpx) and returns `PackageVersionResult` or `PackageVersionError`. Optional in-memory TTL cache wraps the dispatch layer.

**Cooldown support:** The dispatcher accepts an optional `cooldown_days` parameter. When set, it fetches version history (via separate `fetch_*_version_history()` functions) and returns the highest version published before `today - cooldown_days`. Supported by 7 ecosystems (NPM, PyPI, RubyGems, PHP, Rust, Helm ChartMuseum, NuGet). Unsupported ecosystems (Go, Dart, Swift, Docker, Helm OCI, Terraform, Maven) fall back to latest with `cooldown_applied=False`. The `HISTORY_FETCHER_NAMES` dict in the dispatcher maps ecosystems to their history functions.

**Data models:** `get_latest_package_versions_pkg/structs.py` defines `Ecosystem` enum, `PackageVersionRequest`, `PackageVersionResult`, `PackageVersionError`, and `VersionHistoryEntry`. The `version_hint` field is only used by Docker and Helm OCI fetchers for tag matching.

**GitHub Actions module:** `get_github_actions_pkg/` fetches action.yml metadata and optionally README content via GitHub raw content and Git APIs.

**Tools module:** `get_latest_tools_pkg/` shells out to `mise` to get tool versions, filtering to stable numeric versions only.

## Key Design Patterns

- **Async-first:** All registry API calls use `httpx.AsyncClient` with concurrent execution via `asyncio.gather`
- **Graceful degradation:** Responses include both successful results and errors — one failing package doesn't block others
- **pytest asyncio_mode = "auto":** No need for `@pytest.mark.asyncio` decorators on async tests
- **Integration tests hit real APIs:** Tests use real registry endpoints with minimum version assertions to detect regressions

## Environment Variables

- `GITHUB_PAT` — GitHub personal access token (avoids API rate limits for GitHub Actions and Go fetchers)
- `PACKAGE_VERSION_CACHE_ENABLED` — Enable in-memory TTL cache (default: false)
- `PACKAGE_VERSION_CACHE_TTL_SECONDS` — Cache TTL (default: 3600)
- `PACKAGE_VERSION_CACHE_MAX_SIZE_BYTES` — Max cache size (default: 67108864 / 64MB)
