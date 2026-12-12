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
    def _no_parent_segments(cls, path: str | MISSING) -> str | MISSING:
        if path is not MISSING and ".." in path.split("/"):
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


# What each built-in step produces:
# - "start": the location and metadata document that contain the locator
#   (a Zarr group, or the directory of a standalone JSON file)
# - "location": a location without a new metadata document (`relative`)
# - "zarr_node": a Zarr group or array and its `zarr.json` (`zarr`)
# - "document": a standalone JSON document; its directory is the location (`json`)
# - "declaration": an object selected by ID (`id`)
# Custom steps produce something only their extension knows (None).
StepResult = Literal["start", "location", "zarr_node", "document", "declaration"]

_PRODUCES: dict[type[BaseModel], StepResult] = {
    RelativeLocatorStep: "location",
    ZarrLocatorStep: "zarr_node",
    JsonLocatorStep: "document",
    IdLocatorStep: "declaration",
}

# Which results each built-in step can be applied to. Nothing built-in accepts
# a declaration. `json` reads the current location as a file, so it needs a
# location from a `relative` step, not a Zarr node or a directory.
_ACCEPTS: dict[type[BaseModel], frozenset[StepResult]] = {
    RelativeLocatorStep: frozenset({"start", "location", "zarr_node", "document"}),
    ZarrLocatorStep: frozenset({"start", "location", "zarr_node", "document"}),
    JsonLocatorStep: frozenset({"location"}),
    IdLocatorStep: frozenset({"start", "zarr_node", "document"}),
}


class Locator(BaseModel):
    # Each step is applied to the result of the previous step (the first one to
    # the location and document containing the locator). The locator locates
    # the result of its last step.
    steps: Annotated[tuple[LocatorStep, ...], Field(min_length=1)]

    @model_validator(mode="after")
    def _steps_accept_previous_result(self) -> Self:
        prev: StepResult | None = "start"
        for step in self.steps:
            accepts = _ACCEPTS.get(type(step))
            # Custom steps, and steps after a custom step, can't be checked.
            if accepts is not None and prev is not None and prev not in accepts:
                raise ValueError(
                    f"`{step.type}` step cannot be applied to the result `{prev}`"
                )
            prev = _PRODUCES.get(type(step))
        return self

    @property
    def result(self) -> StepResult | None:
        """What the locator locates, or None if a custom step decides."""
        return _PRODUCES.get(type(self.steps[-1]))


def _locates(*allowed: StepResult, what: str):
    def check(locator: Locator) -> Locator:
        if locator.result is not None and locator.result not in allowed:
            raise ValueError(f"locator must locate {what}, not a `{locator.result}`")
        return locator

    return AfterValidator(check)


# Multiscale array `ref`: a Zarr array.
ArrayLocator = Annotated[Locator, _locates("zarr_node", what="a Zarr array")]
# Node reference `ref`: the content node of a document, or a declared node.
NodeLocator = Annotated[
    Locator, _locates("zarr_node", "document", "declaration", what="a node")
]


class _CoordinateSystemAxis(BaseModel):
    name: Name
    unit: str | MISSING = MISSING  # SHOULD
    discrete: bool | MISSING = MISSING  # MAY
    long_name: Name | MISSING = MISSING  # MAY


class IndexCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["index"]


class SpaceCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["space"]


class TimeCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["time"]


class ChannelCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["channel"]


class CoordinateCoordinateSystemAxis(_CoordinateSystemAxis):
    type: Literal["coordinate"]


class CustomCoordinateSystemAxis(_CoordinateSystemAxis):
    model_config = ConfigDict(extra="allow")

    type: Type


CoordinateSystemAxis = Annotated[
    IndexCoordinateSystemAxis
    | SpaceCoordinateSystemAxis
    | TimeCoordinateSystemAxis
    | ChannelCoordinateSystemAxis
    | CoordinateCoordinateSystemAxis
    | CustomCoordinateSystemAxis,
    OpenTypeUnion(),
]


class CoordinateSystem(BaseModel):
    type: Literal["coordinate_system"]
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
    # No other fields; in particular no `input` or `output`.
    model_config = ConfigDict(extra="forbid")

    type: Literal["scale"]
    scale: tuple[float, ...]


class TranslationDownsamplingCoordinateTransformation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["translation"]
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


class _NodeDefinition(BaseModel):
    # `ref` is reserved for node references: a node definition must not have it.
    @model_validator(mode="before")
    @classmethod
    def _no_ref(cls, data: object) -> object:
        if isinstance(data, dict) and "ref" in data:
            raise ValueError("a node definition must not have a `ref` field")
        return data


class MultiscaleNode(_NodeDefinition):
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


class CollectionNode(_NodeDefinition):
    type: Literal["collection"] = "collection"
    id: Id
    name: Name | MISSING = MISSING
    # Node definitions and node references of any node type.
    nodes: tuple[NodeEntry, ...]
    traits: tuple[Trait, ...] | MISSING = MISSING


class CustomNode(_NodeDefinition):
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
    ref: NodeLocator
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
