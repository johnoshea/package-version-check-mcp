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
