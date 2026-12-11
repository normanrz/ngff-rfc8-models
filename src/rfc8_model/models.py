from __future__ import annotations

from typing import Annotated, Literal, Self

from pydantic import (
    MISSING,
    AfterValidator,
    BaseModel,
    ConfigDict,
    Discriminator,
    Field,
    StringConstraints,
    Tag,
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
    # Fields, and which results of a previous step the step accepts and
    # produces, are defined by the extension.
    model_config = ConfigDict(extra="allow")

    type: Type


LocatorStep = Annotated[
    RelativeLocatorStep
    | ZarrLocatorStep
    | JsonLocatorStep
    | IdLocatorStep
    | CustomLocatorStep,
    OpenTypeUnion(),
]


_BUILTIN_STEPS = (RelativeLocatorStep, ZarrLocatorStep, JsonLocatorStep, IdLocatorStep)


class Locator(BaseModel):
    # Each step is applied to the result of the previous step (the first one to
    # the location and document containing the locator). The locator locates
    # the result of its last step.
    steps: Annotated[tuple[LocatorStep, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _steps_accept_previous_result(self) -> Self:
        # An `id` step produces a declaration, and no built-in step type can be
        # applied to a declaration. A custom step type may accept one, which
        # cannot be checked here.
        for prev, step in zip(self.steps, self.steps[1:]):
            if isinstance(prev, IdLocatorStep) and isinstance(step, _BUILTIN_STEPS):
                raise ValueError(
                    f"a `{step.type}` step cannot be applied to the result of an `id` step"
                )
        return self

    @property
    def ends_with_id_step(self) -> bool:
        return isinstance(self.steps[-1], IdLocatorStep)


def _locates_array(locator: Locator) -> Locator:
    # The locator must locate a Zarr array; an `id` step results in a declaration.
    if locator.ends_with_id_step:
        raise ValueError("a locator ending with an `id` step cannot locate a Zarr array")
    return locator


ArrayLocator = Annotated[Locator, AfterValidator(_locates_array)]


class _CoordinateSystemAxis(BaseModel):
    name: Name
    unit: str | MISSING = MISSING  # SHOULD
    discrete: bool | MISSING = MISSING  # MAY
    long_name: Name | MISSING = MISSING  # MAY


class ArrayCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["array"]


class SpaceCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["space"]


class TimeCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["time"]


class ChannelCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["channel"]


class CoordinateCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["coordinate"]


class DisplacementCoordinateSystemAxis(_CoordinateSystemAxis):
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
    type: Literal["coordinate_system"] = "coordinate_system"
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


class TranslationCoordinateTransformation(_CoordinateTransformation):
    type: Literal["translation"] = "translation"
    translation: tuple[float, ...]


class AffineCoordinateTransformation(_CoordinateTransformation):
    type: Literal["affine"] = "affine"
    affine: tuple[tuple[float, ...], ...]


class CustomCoordinateTransformation(_CoordinateTransformation):
    model_config = ConfigDict(extra="allow")

    type: Type


CoordinateTransformation = Annotated[
    IdentityCoordinateTransformation
    | ScaleCoordinateTransformation
    | TranslationCoordinateTransformation
    | AffineCoordinateTransformation
    | CustomCoordinateTransformation,
    OpenTypeUnion(),
]


class ScaleDownsamplingCoordinateTransformation(BaseModel):
    type: Literal["scale"] = "scale"
    scale: tuple[float, ...]


class TranslationDownsamplingCoordinateTransformation(BaseModel):
    type: Literal["translation"] = "translation"
    translation: tuple[float, ...]


class MultiscaleNodeArray(BaseModel):
    name: Name | MISSING = MISSING
    ref: ArrayLocator | MISSING = MISSING
    # A single `scale`, or a `scale` followed by a `translation`. Required on
    # every array except the highest-resolution one (see MultiscaleNode).
    downsampling_transformations: (
        tuple[ScaleDownsamplingCoordinateTransformation]
        | tuple[
            ScaleDownsamplingCoordinateTransformation,
            TranslationDownsamplingCoordinateTransformation,
        ]
        | MISSING
    ) = MISSING


class MultiscaleNode(BaseModel):
    type: Literal["multiscale"] = "multiscale"
    id: Id
    name: Name | MISSING = MISSING
    data: tuple[MultiscaleNodeArray, ...]
    coordinate_systems: tuple[CoordinateSystem, ...]
    coordinate_transformations: tuple[CoordinateTransformation, ...]
    traits: tuple[Trait, ...] | MISSING = MISSING

    @model_validator(mode="after")
    def _lower_levels_have_downsampling(self) -> Self:
        if any(a.downsampling_transformations is MISSING for a in self.data[1:]):
            raise ValueError(
                "all but the highest-resolution array need `downsampling_transformations`"
            )
        return self


class CollectionNode(BaseModel):
    type: Literal["collection"] = "collection"
    id: Id
    name: Name | MISSING = MISSING
    # Node definitions and node references of any node type.
    nodes: tuple[NodeEntry, ...]
    traits: tuple[Trait, ...] | MISSING = MISSING


class CustomNode(BaseModel):
    # Body fields are defined by the extension; none of them may be named `ref`.
    model_config = ConfigDict(extra="allow")

    type: Type
    id: Id
    name: Name | MISSING = MISSING
    traits: tuple[Trait, ...] | MISSING = MISSING


class _NodeReference(BaseModel):
    # A node reference has exactly these fields, and none of the body fields of
    # its node type. `name` and `traits` apply in the context of the
    # referencing collection: they replace the referenced node's `name` and
    # its traits of the same `type` (as a whole, not field by field).
    model_config = ConfigDict(extra="forbid")

    id: Id  # may differ from the referenced node's id
    name: Name | MISSING = MISSING
    # Locates the content node of a metadata document or a node declared in
    # the same or another document, e.g. with a final `id` step. Same-document
    # references are allowed; only cycles are errors (not checked here).
    ref: Locator
    traits: tuple[Trait, ...] | MISSING = MISSING


class MultiscaleNodeReference(_NodeReference):
    type: Literal["multiscale"] = "multiscale"


class CollectionNodeReference(_NodeReference):
    type: Literal["collection"] = "collection"


class CustomNodeReference(_NodeReference):
    type: Type


class SceneTrait(BaseModel):
    type: Literal["scene"] = "scene"
    coordinate_systems: tuple[CoordinateSystem, ...] | MISSING = MISSING
    coordinate_transformations: tuple[CoordinateTransformation, ...]


class CustomTrait(BaseModel):
    model_config = ConfigDict(extra="allow")

    type: Type


# Any trait type may be used on a node and on the OME-Zarr envelope.
Trait = Annotated[SceneTrait | CustomTrait, OpenTypeUnion()]

NodeDefinition = Annotated[
    MultiscaleNode | CollectionNode | CustomNode, OpenTypeUnion()
]
NodeReference = Annotated[
    MultiscaleNodeReference | CollectionNodeReference | CustomNodeReference,
    OpenTypeUnion(),
]


def _node_form(value: object) -> str:
    has_ref = "ref" in value if isinstance(value, dict) else hasattr(value, "ref")
    return "reference" if has_ref else "definition"


# An entry in a collection's `nodes`: a node reference if it has `ref`,
# a node definition otherwise.
NodeEntry = Annotated[
    Annotated[NodeDefinition, Tag("definition")]
    | Annotated[NodeReference, Tag("reference")],
    Discriminator(_node_form),
]

# The content node of a metadata document is always a node definition.
Node = NodeDefinition
