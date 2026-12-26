"""Typed records exchanged across the filesystem, lock, package and UI layers."""

from typing import Literal, TypedDict

FileHashes = dict[str, str]
ChangeAction = Literal["install", "update", "remove", "unchanged"]


ManifestExtras = TypedDict(
    "ManifestExtras",
    {"license": str, "compatibility": str, "metadata": dict[str, str], "allowed-tools": str},
    total=False,
)


class ManifestInfo(ManifestExtras):
    name: str
    description: str
    files: FileHashes


class SkillLockOptions(TypedDict, total=False):
    executable: dict[str, dict[str, bool]]


class SkillLock(SkillLockOptions):
    schema: int
    skills: dict[str, FileHashes]


class Diff(TypedDict):
    status: str
    added: list[str]
    removed: list[str]
    changed: list[str]


class PackageMetadata(TypedDict):
    name: str
    version: str
    requires: dict[str, str]
    profile: str


class PackageEntry(TypedDict):
    version: str
    requires: dict[str, str]
    profile: str
    files: FileHashes


PackageSet = dict[str, PackageEntry]


class PackageLock(TypedDict):
    schema: int
    packages: PackageSet


class PackageStatus(Diff):
    name: str
    version: str
    target: str


class ChangeReport(TypedDict):
    name: str
    target: str
    path: str
    action: ChangeAction
    from_version: str | None
    to_version: str | None


class ReconcileReport(TypedDict):
    applied: bool
    changes: list[ChangeReport]
    backup: str | None


class BundleFile(TypedDict):
    sha256: str
    data: str


class BundleEntry(PackageMetadata):
    files: dict[str, BundleFile]


BundleRecords = dict[tuple[str, str], BundleEntry]
