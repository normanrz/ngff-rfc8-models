from __future__ import annotations

from typing import Literal, Self

from pydantic import MISSING, BaseModel

from .extensions import ExtensionManifest
from .models import DocumentTrait, Node


class OmeAttributes(BaseModel):
    version: Literal["0.9dev42"] = "0.9dev42"
    extension_manifest: ExtensionManifest | MISSING = MISSING
    traits: tuple[DocumentTrait, ...] | MISSING = MISSING
    content: Node


class Attributes(BaseModel):
    ome: OmeAttributes


class ZarrJson(BaseModel):
    node_type: Literal["group", "array"] = "group"
    zarr_format: Literal[3] = 3
    attributes: Attributes

    @classmethod
    def with_ome(
        cls, node: Node, traits: tuple[DocumentTrait, ...] | MISSING = MISSING
    ) -> Self:
        return cls(
            attributes=Attributes(ome=OmeAttributes(content=node, traits=traits))
        )

    @property
    def path(self) -> str:
        return ""


class StandaloneJson(BaseModel):
    ome: OmeAttributes

    @classmethod
    def with_ome(
        cls, node: Node, traits: tuple[DocumentTrait, ...] | MISSING = MISSING
    ) -> Self:
        return cls(ome=OmeAttributes(content=node, traits=traits))

    @property
    def path(self) -> str:
        return ""
