from __future__ import annotations

from typing import Literal, Self

from pydantic import MISSING, BaseModel

from .extensions import ExtensionManifest, NonEmpty
from .models import Node, Trait


class OmeAttributes(BaseModel):
    version: NonEmpty
    extension_manifest: ExtensionManifest | MISSING = MISSING
    # Traits of the metadata document, not of its content node: they don't
    # move with the content node and are not merged into node references.
    # IDs declared in them share the document's ID namespace.
    traits: tuple[Trait, ...] | MISSING = MISSING
    content: Node


VERSION = "0.9dev42"


def _ome(
    node: Node,
    traits: tuple[Trait, ...] | MISSING,
    extension_manifest: ExtensionManifest | MISSING,
    version: str,
) -> OmeAttributes:
    return OmeAttributes(
        version=version,
        content=node,
        traits=traits,
        extension_manifest=extension_manifest,
    )


class Attributes(BaseModel):
    ome: OmeAttributes


class ZarrJson(BaseModel):
    node_type: Literal["group", "array"] = "group"
    zarr_format: Literal[3] = 3
    attributes: Attributes

    @classmethod
    def with_ome(
        cls,
        node: Node,
        traits: tuple[Trait, ...] | MISSING = MISSING,
        extension_manifest: ExtensionManifest | MISSING = MISSING,
        version: str = VERSION,
    ) -> Self:
        ome = _ome(node, traits, extension_manifest, version)
        return cls(attributes=Attributes(ome=ome))

    @property
    def path(self) -> str:
        return ""


class StandaloneJson(BaseModel):
    ome: OmeAttributes

    @classmethod
    def with_ome(
        cls,
        node: Node,
        traits: tuple[Trait, ...] | MISSING = MISSING,
        extension_manifest: ExtensionManifest | MISSING = MISSING,
        version: str = VERSION,
    ) -> Self:
        return cls(ome=_ome(node, traits, extension_manifest, version))

    @property
    def path(self) -> str:
        return ""
