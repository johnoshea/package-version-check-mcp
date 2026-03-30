# Contributing

## Prerequisites

- **Python 3.12+**
- **mise-en-place** (for `get_supported_tools` / `get_latest_tool_versions` tests) -- see [installation instructions](https://mise.jdx.dev/installing-mise.html)
- **Docker** (only for end-to-end tests)

## Setup

The project uses two separate virtual environments to avoid dependency conflicts between Poetry (the build tool) and the project itself.

```bash
# Create both venvs
python -m venv .poetry
python -m venv .venv

# Install Poetry into its own venv
.poetry/bin/pip install -r requirements-poetry.txt

# Install project + dev dependencies into the project venv
.poetry/bin/poetry sync --all-extras
```

Make sure your `.venv` is active (or no venv is active) when running `poetry` commands -- never the `.poetry` venv.

## Running Tests

All test commands use `.poetry/bin/poetry run` to ensure they execute inside the project venv.

```bash
# Run all unit tests (fast, no network calls)
.poetry/bin/poetry run pytest tests/test_unit.py -v

# Run a single unit test
.poetry/bin/poetry run pytest tests/test_unit.py::test_select_cooled_down_version_basic -v

# Run integration tests for a specific tool (hits real APIs)
.poetry/bin/poetry run pytest tests/test_integration_get_latest_package_versions.py -v
.poetry/bin/poetry run pytest tests/test_integration_get_github_action_versions.py -v
.poetry/bin/poetry run pytest tests/test_integration_get_latest_tool_versions.py -v
.poetry/bin/poetry run pytest tests/test_integration_get_supported_tools.py -v

# Run tests matching a keyword
.poetry/bin/poetry run pytest tests/test_unit.py -k "cooldown" -v

# Run everything (unit + integration, excludes e2e)
.poetry/bin/poetry run pytest tests/ --ignore=tests/test_e2e.py -v

# Run end-to-end tests (requires Docker)
.poetry/bin/poetry run pytest tests/test_e2e.py -v
```

### Test structure

| File | What it tests | Network? |
|------|---------------|----------|
| `test_unit.py` | Version parsing, tag matching, cooldown selection algorithm, fetcher history extraction (mocked HTTP) | No |
| `test_integration_get_latest_package_versions.py` | All 14 ecosystems against real registries, cooldown with real APIs, cache behavior | Yes |
| `test_integration_get_github_action_versions.py` | GitHub Actions metadata fetching | Yes |
| `test_integration_get_latest_tool_versions.py` | mise tool version lookups | Yes (requires `mise` on PATH) |
| `test_integration_get_supported_tools.py` | mise registry listing | Yes (requires `mise` on PATH) |
| `test_e2e.py` | Full MCP server in Docker container | Yes (requires Docker) |

### Environment variables for tests

- `GITHUB_PAT` -- GitHub personal access token (no scopes needed). Recommended to avoid rate limits on GitHub Actions and Go module tests.

## Running the Server Locally

```bash
# stdio mode (for MCP clients)
.poetry/bin/poetry run python -m package_version_check_mcp.main

# HTTP mode (for browser/curl testing)
.poetry/bin/poetry run python -m package_version_check_mcp.main --mode=http
# Server starts on http://0.0.0.0:8000
```

## Project Structure

```
src/package_version_check_mcp/
  main.py                              # FastMCP server, tool definitions
  get_latest_package_versions_pkg/
    structs.py                         # Data models (Ecosystem, PackageVersionRequest, etc.)
    dispatcher.py                      # Routes requests to fetchers, cooldown logic
    fetchers/
      npm.py, pypi.py, ...             # One file per ecosystem, each with fetch_*_version()
                                       #   and optionally fetch_*_version_history()
  get_github_actions_pkg/              # GitHub Actions metadata fetching
  get_latest_tools_pkg/                # mise tool version lookups
  utils/
    version_parser.py                  # Vendored version parser (from Python packaging lib)
```

## Updating Dependencies

- **External update** (e.g. Renovate updated `pyproject.toml`): `poetry sync --all-extras`
- **You updated a dependency**: `poetry update && poetry sync --all-extras`
- **Update transitive deps only**: `poetry update && poetry sync --all-extras`

## Building the Docker Image

```bash
docker build -t package-version-check-mcp .
```
