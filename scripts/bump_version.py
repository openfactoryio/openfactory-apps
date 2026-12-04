"""
Bump the project version and OpenFactory Core dependency in pyproject.toml.

This script updates the `version` field under the [project] section of
pyproject.toml and pins the OpenFactory Core dependency to the matching Git tag.
It is typically used as part of a CI/CD pipeline or a release workflow to automate
semantic versioning.

Usage:
    python scripts/bump_version.py <new_version>

Example:
    python scripts/bump_version.py 0.3.1

Arguments:
    <new_version>  The new version string to set (e.g., 1.2.3 or 1.2.3rc1)

Notes:
    - It will update the version and OpenFactory Core dependency in-place.
    - OpenFactory extras and unrelated dependencies are preserved.
    - If pyproject.toml or a required field or dependency is missing,
      or multiple Core dependencies are found, the script will exit with
      an error without writing changes.

Dependency:
    - Requires `tomlkit` to be installed:
        pip install -r scripts/requirements_scripts.txt
"""


from pathlib import Path
import re
import sys
from tomlkit import parse, dumps


def bump_version(version: str) -> None:
    """
    Update the project version and OpenFactory Core dependency in pyproject.toml.

    Args:
        version (str): New version string, e.g., "0.3.1"
    """
    pyproject_path = Path(__file__).resolve().parent.parent / "pyproject.toml"

    if not pyproject_path.exists():
        print("ERROR: pyproject.toml not found.")
        sys.exit(1)

    with pyproject_path.open("r", encoding="utf-8") as f:
        toml_doc = parse(f.read())

    if "project" not in toml_doc or "version" not in toml_doc["project"]:
        print("ERROR: [project] section or version field not found.")
        sys.exit(1)

    # Locate the OpenFactory Core dependency independently of its extras
    dependency_pattern = re.compile(
        r"^(openfactory(?:\[[^\]]+\])?\s*@\s*"
        r"git\+https://github\.com/openfactoryio/"
        r"openfactory-core\.git@).+$"
    )
    dependencies = toml_doc["project"].get("dependencies", [])
    matches = []

    for i, dep in enumerate(dependencies):
        match = dependency_pattern.fullmatch(dep)
        if match:
            matches.append((i, match.group(1)))

    if not matches:
        print("ERROR: OpenFactory Core dependency not found — no update made.")
        sys.exit(1)

    if len(matches) != 1:
        print("ERROR: Multiple OpenFactory Core dependencies found — no update made.")
        sys.exit(1)

    # Update the version and dependency, preserving the existing extras
    old_version = toml_doc["project"]["version"]
    toml_doc["project"]["version"] = version
    index, dependency_prefix = matches[0]
    dependencies[index] = f"{dependency_prefix}v{version}"

    # Write back to file
    with pyproject_path.open("w", encoding="utf-8") as f:
        f.write(dumps(toml_doc))

    print(f"Version updated: {old_version} → {version}")
    print(f"OpenFactory Core dependency pinned to: v{version}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        print("Usage: bump_version.py <new_version>")
        sys.exit(1)

    bump_version(sys.argv[1])
