from __future__ import annotations

from typing import Annotated, ClassVar, Literal, Self

from pydantic import (
    MISSING,
    AfterValidator,
    BaseModel,
    Field,
    StringConstraints,
    field_validator,
    model_validator,
)

from .utils import OpenTypeUnion

Name = Annotated[str, StringConstraints(pattern="^.+$")]
Id = Annotated[str, StringConstraints(pattern="^[a-zA-Z0-9-_.]+$")]
Type = Annotated[str, StringConstraints(pattern="^.+$")]

CustomPathFormat = Annotated[str, StringConstraints(pattern="^.+$")]


class RelativeLocatorStep(BaseModel):
    type: Literal["relative"] = "relative"
    path: Annotated[str, StringConstraints(pattern="^.+$")]


class ZarrLocatorStep(BaseModel):
    type: Literal["zarr"] = "zarr"
    # Navigates below the current Zarr group; `..` is not allowed.
    path: Annotated[str, StringConstraints(pattern="^.+$")] | MISSING = MISSING

    @field_validator("path")
    @classmethod
    def _no_parent_segments(cls, path: str) -> str:
        if ".." in path.split("/"):
            raise ValueError("a `zarr` step path must not contain `..`")
        return path


class JsonLocatorStep(BaseModel):
    type: Literal["json"] = "json"


class IdLocatorStep(BaseModel):
    type: Literal["id"] = "id"
    id: Id


class CustomLocatorStep(BaseModel):
    type: Type


LocatorStep = Annotated[
    RelativeLocatorStep
    | ZarrLocatorStep
    | JsonLocatorStep
    | IdLocatorStep
    | CustomLocatorStep,
    OpenTypeUnion(),
]


class Locator(BaseModel):
    steps: Annotated[tuple[LocatorStep, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _id_step_only_last(self) -> Self:
        if any(isinstance(step, IdLocatorStep) for step in self.steps[:-1]):
            raise ValueError("an `id` step may only be the last step of a locator")
        return self

    @property
    def has_id_step(self) -> bool:
        return isinstance(self.steps[-1], IdLocatorStep)


def _no_id_step(locator: Locator) -> Locator:
    if locator.has_id_step:
        raise ValueError("this locator must not contain an `id` step")
    return locator


ArrayLocator = Annotated[Locator, AfterValidator(_no_id_step)]


class _CoordinateSystemAxis(BaseModel):
    id: Id
    name: Name | MISSING = MISSING
    unit: str | MISSING  # SHOULD
    discrete: bool | MISSING = MISSING  # MAY
    long_name: Name | MISSING = MISSING  # MAY


class ArrayCoordinateSystemAxis(BaseModel):
    type: Literal["array"]


class SpaceCoordinateSystemAxis(BaseModel):
    type: Literal["space"]


class TimeCoordinateSystemAxis(BaseModel):
    type: Literal["time"]


class ChannelCoordinateSystemAxis(BaseModel):
    type: Literal["channel"]


class CoordinateCoordinateSystemAxis(BaseModel):
    type: Literal["coordinate"]


class DisplacementCoordinateSystemAxis(BaseModel):
    type: Literal["displacement"]


class CustomCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Type


CoordinateSystemAxis = Annotated[
    ArrayCoordinateSystemAxis
    | SpaceCoordinateSystemAxis
    | TimeCoordinateSystemAxis
    | ChannelCoordinateSystemAxis
    | CoordinateCoordinateSystemAxis
    | DisplacementCoordinateSystemAxis
    | CustomCoordinateSystemAxis,
    OpenTypeUnion(),
]


class CoordinateSystem(BaseModel):
    id: Id
    name: Name | MISSING = MISSING
    axes: list[CoordinateSystemAxis]


class _CoordinateTransformation(BaseModel):
    name: Name | MISSING = MISSING
    input: Locator
    output: Locator


class IdentityCoordinateTransformation(_CoordinateTransformation):
    type: Literal["identity"] = "identity"


class ScaleCoordinateTransformation(_CoordinateTransformation):
    type: Literal["scale"] = "scale"
    scale: tuple[float, ...]


class TranslateCoordinateTransformation(_CoordinateTransformation):
    type: Literal["translate"] = "translate"
    translate: tuple[float, ...]


class AffineCoordinateTransformation(_CoordinateTransformation):
    type: Literal["affine"] = "affine"
    affine: tuple[tuple[float, ...], ...]


class CustomCoordinateTransformation(_CoordinateTransformation):
    type: Type


CoordinateTransformation = Annotated[
    IdentityCoordinateTransformation
    | ScaleCoordinateTransformation
    | TranslateCoordinateTransformation
    | AffineCoordinateTransformation
    | CustomCoordinateTransformation,
    OpenTypeUnion(),
]


class ScaleDownsamplingCoordinateTransformation(BaseModel):
    type: Literal["scale"] = "scale"
    scale: tuple[float, ...]


class TranslateDownsamplingCoordinateTransformation(BaseModel):
    type: Literal["translate"] = "translate"
    translate: tuple[float, ...]


class MultiscaleNodeArray(BaseModel):
    type: Literal["singlescale"] = "singlescale"  # ??
    id: Id | MISSING = MISSING
    name: Name | MISSING = MISSING
    ref: ArrayLocator | MISSING = MISSING
    downsamplingTransformations: (
        tuple[ScaleDownsamplingCoordinateTransformation]
        | tuple[
            ScaleDownsamplingCoordinateTransformation,
            TranslateDownsamplingCoordinateTransformation,
        ]
        | tuple[
            TranslateDownsamplingCoordinateTransformation,
            ScaleDownsamplingCoordinateTransformation,
        ]
    )


class MultiscaleNode(BaseModel):
    type: Literal["multiscale"] = "multiscale"
    id: Id | MISSING = MISSING
    name: Name | MISSING = MISSING
    coordinate_systems: tuple[CoordinateSystem, ...]
    coordinate_transformations: tuple[CoordinateTransformation, ...] | MISSING = MISSING
    arrays: tuple[MultiscaleNodeArray, ...]
    traits: tuple[Trait, ...] | MISSING = MISSING


class MultiscaleNodeReference(BaseModel):
    type: Literal["multiscale"] = "multiscale"
    id: Id
    name: Name | MISSING = MISSING
    ref: Locator
    traits: tuple[Trait, ...] | MISSING = MISSING


class CollectionNode(BaseModel):
    type: Literal["collection"] = "collection"
    id: Id
    name: Name | MISSING = MISSING
    nodes: tuple[CollectionNode | CollectionNodeReference | LeafNodeReference, ...]
    traits: tuple[Trait, ...] | MISSING = MISSING


class CollectionNodeReference(BaseModel):
    type: Literal["collection"] = "collection"
    id: Id
    name: Name | MISSING = MISSING
    ref: Locator
    traits: tuple[Trait, ...] | MISSING = MISSING


class CustomLeafNode(BaseModel):
    type: Type
    id: Id
    name: Name | MISSING = MISSING
    traits: tuple[Trait, ...] | MISSING = MISSING


class CustomLeafNodeReference(BaseModel):
    type: Type
    id: Id
    name: Name | MISSING = MISSING
    ref: Locator
    traits: tuple[Trait, ...] | MISSING = MISSING


TraitUsage = Literal["node", "document"]


class SceneTrait(BaseModel):
    # May be used on nodes and as a document trait on the OME-Zarr envelope.
    usable_on: ClassVar[frozenset[TraitUsage]] = frozenset({"node", "document"})

    type: Literal["scene"] = "scene"
    coordinate_systems: tuple[CoordinateSystem, ...] | MISSING = MISSING
    coordinate_transformations: tuple[CoordinateTransformation, ...]


class CustomTrait(BaseModel):
    # Custom trait types are node-only unless their extension states that they
    # may be used on the envelope. That opt-in is not visible in the document
    # itself, so it cannot be checked here.
    usable_on: ClassVar[frozenset[TraitUsage]] = frozenset({"node"})

    type: Type


Trait = Annotated[SceneTrait | CustomTrait, OpenTypeUnion()]

# Traits in the `traits` field of the OME-Zarr envelope. They apply to the
# metadata document, not to its content node: they don't move with the content
# node and are not merged into the traits of node references. IDs declared in
# them share the document's ID namespace with the content node.
DocumentTrait = Annotated[SceneTrait | CustomTrait, OpenTypeUnion()]

LeafNodeReference = Annotated[
    MultiscaleNodeReference | CustomLeafNodeReference, OpenTypeUnion()
]
Node = Annotated[MultiscaleNode | CollectionNode | CustomLeafNode, OpenTypeUnion()]
NodeReference = Annotated[
    MultiscaleNodeReference | CollectionNodeReference | CustomLeafNodeReference,
    OpenTypeUnion(),
]
