from enum import Enum
from typing import Optional

from pydantic import BaseModel


class Ecosystem(str, Enum):
    """Supported package ecosystems."""

    NPM = "npm"
    PyPI = "pypi"
    Docker = "docker"
    NuGet = "nuget"
    MavenGradle = "maven_gradle"
    Helm = "helm"
    TerraformProvider = "terraform_provider"
    TerraformModule = "terraform_module"
    Go = "go"
    PHP = "php"
    RubyGems = "rubygems"
    Rust = "rust"
    Swift = "swift"
    Dart = "dart"


class PackageVersionRequest(BaseModel):
    """Request for a package version lookup."""

    ecosystem: Ecosystem
    package_name: str
    version_hint: Optional[str] = None


class VersionHistoryEntry(BaseModel):
    """A single version with its publication date, used for cooldown selection."""

    version: str
    published_on: str  # ISO 8601 date or datetime string


class PackageVersionResult(BaseModel):
    """Successful package version lookup result."""

    ecosystem: Ecosystem
    package_name: str
    latest_version: str
    digest: Optional[str] = None
    published_on: Optional[str] = None
    cooldown_applied: Optional[bool] = None
    actual_latest_version: Optional[str] = None


class PackageVersionError(BaseModel):
    """Error during package version lookup."""

    ecosystem: Ecosystem
    package_name: str
    error: str


class GetLatestVersionsResponse(BaseModel):
    """Response from get_latest_package_versions tool."""

    result: list[PackageVersionResult]
    lookup_errors: list[PackageVersionError]
