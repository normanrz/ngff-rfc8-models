"""The ``https://omezarr.webknossos.org/v1`` RFC-8 extension.

It holds the parts of a WEBKNOSSOS ``datasource-properties.json`` that core
RFC-8 cannot express. Every custom ``type`` is the extension id, ``#`` and a
local name. The local name is also the ``$defs`` key in the generated JSON
schema. The major version is part of the id, so a breaking change gets a new
id (``.../v2``); ``EXT_VERSION`` tracks compatible minor versions.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal, Self

from pydantic import MISSING, BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from .extensions import Extension, ExtensionManifestSchema
from .models import Id, Locator, Name

EXT = "https://omezarr.webknossos.org/v1"
EXT_VERSION = "1.0"
SCHEMA_URL = f"{EXT}/schema.json"


def t(local: str) -> str:
    """Full custom type name for a local name."""
    return f"{EXT}#{local}"


MANIFEST = Extension(
    id=EXT,
    version=EXT_VERSION,
    name="WEBKNOSSOS",
    description="WEBKNOSSOS dataset properties that core RFC-8 cannot express.",
    homepage="https://docs.webknossos.org/webknossos-py/spec/datasource_properties.html",
    schemas=[ExtensionManifestSchema(type="jsonschema", url=SCHEMA_URL)],
)

# All field names are snake_case, also in nested objects. The one exception is
# `default_view_configuration`: it is copied verbatim from WEBKNOSSOS, because
# its keys include layer names.
JsonObject = dict[str, Any]


class _Ext(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- nested objects -------------------------------------------------------


class DatasetId(_Ext):
    name: str
    team: str


class VoxelSize(_Ext):
    factor: tuple[float, float, float]
    unit: str


class Correspondences(_Ext):
    source: list[tuple[float, float, float]]
    target: list[tuple[float, float, float]]


# --- traits ---------------------------------------------------------------


class Dataset(_Ext):
    """On the root collection: dataset-level properties that are not derivable."""

    type: Literal[f"{EXT}#dataset"] = f"{EXT}#dataset"
    # legacy `id` object of datasource-properties.json
    id: DatasetId | MISSING = MISSING
    # only written when the dataset has no layers to carry the voxel size
    voxel_size: VoxelSize | MISSING = MISSING


class ViewConfiguration(_Ext):
    """On a collection (dataset) or multiscale (layer): viewer defaults."""

    type: Literal[f"{EXT}#view_configuration"] = f"{EXT}#view_configuration"
    default_view_configuration: JsonObject


class BoundingBox(_Ext):
    """On a multiscale: the region of the highest-resolution array that holds data.

    One entry per dimension of that array, in its dimension order, in voxels.
    Without this trait the whole array holds data. Named like the array
    `bounds` of ZEP 12 (https://github.com/zarr-developers/zeps/pull/72), which
    could eventually replace this trait. Everything else WEBKNOSSOS knows
    about a layer (element class, channel count, additional axes) comes from
    the array.
    """

    type: Literal[f"{EXT}#bounding_box"] = f"{EXT}#bounding_box"
    inclusive_min: list[int]
    exclusive_max: list[int]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if len(self.inclusive_min) != len(self.exclusive_max):
            raise ValueError("inclusive_min and exclusive_max must have the same length")
        if any(lo > hi for lo, hi in zip(self.inclusive_min, self.exclusive_max)):
            raise ValueError("inclusive_min must not exceed exclusive_max")
        return self


class Segmentation(_Ext):
    """On a multiscale: marks a segmentation (label) layer.

    Has no fields. A stand-in until the labels sub-RFC defines label traits.
    """

    type: Literal[f"{EXT}#segmentation"] = f"{EXT}#segmentation"


class ValueRange(_Ext):
    """On a multiscale: no value in its arrays is below `min` or above `max`.

    Both are optional, but at least one is required. For a segmentation, `max`
    is the largest segment id. Integers are plain JSON integers, even beyond
    2**53 (readers that parse numbers as doubles lose precision).
    """

    type: Literal[f"{EXT}#value_range"] = f"{EXT}#value_range"
    min: int | float | MISSING = MISSING
    max: int | float | MISSING = MISSING

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.min is MISSING and self.max is MISSING:
            raise ValueError("value_range needs `min`, `max` or both")
        if self.min is not MISSING and self.max is not MISSING and self.min > self.max:
            raise ValueError("value_range `min` must not exceed `max`")
        return self


class DerivedFrom(_Ext):
    """On a node: the node was computed from the node that `source` locates."""

    type: Literal[f"{EXT}#derived_from"] = f"{EXT}#derived_from"
    source: Locator


# --- nodes ------------------------------------------------------------------


class _AttachmentNode(_Ext):
    """A file that belongs to a layer, e.g. precomputed meshes.

    Its layer is named by a `derived_from` trait. `data` locates the file
    relative to the document that declares the node; `data_format` is the
    WEBKNOSSOS name of its format (`hdf5`, `zarr3`, `json`, ...).
    """

    id: Id
    name: Name
    data_format: str
    data: Locator
    traits: list[JsonObject] | MISSING = MISSING


class Mesh(_AttachmentNode):
    type: Literal[f"{EXT}#mesh"] = f"{EXT}#mesh"


class Agglomerate(_AttachmentNode):
    type: Literal[f"{EXT}#agglomerate"] = f"{EXT}#agglomerate"


class Connectome(_AttachmentNode):
    type: Literal[f"{EXT}#connectome"] = f"{EXT}#connectome"


class SegmentIndex(_AttachmentNode):
    type: Literal[f"{EXT}#segment_index"] = f"{EXT}#segment_index"


class Cumsum(_AttachmentNode):
    type: Literal[f"{EXT}#cumsum"] = f"{EXT}#cumsum"


# WEBKNOSSOS attachment key -> (node type, whether the key holds a list)
ATTACHMENTS: dict[str, tuple[type[_AttachmentNode], bool]] = {
    "meshes": (Mesh, True),
    "agglomerates": (Agglomerate, True),
    "connectomes": (Connectome, True),
    "segmentIndex": (SegmentIndex, False),
    "cumsum": (Cumsum, False),
}


# --- coordinate transformations ------------------------------------------


class ThinPlateSpline(_Ext):
    """Landmark-based thin plate spline warp, in physical units of input/output."""

    model_config = ConfigDict(extra="allow")  # input/output/name from core
    type: Literal[f"{EXT}#thin_plate_spline"] = f"{EXT}#thin_plate_spline"
    correspondences: Correspondences


# --- locator steps --------------------------------------------------------


class Url(_Ext):
    """An absolute URL (e.g. https://, s3://, gs://), as the first locator step.

    It produces a location; a following core `zarr` step opens the array there.
    """

    type: Literal[f"{EXT}#url"] = f"{EXT}#url"
    url: str


ALL_TYPES = (
    Dataset,
    ViewConfiguration,
    BoundingBox,
    Segmentation,
    ValueRange,
    DerivedFrom,
    Mesh,
    Agglomerate,
    Connectome,
    SegmentIndex,
    Cumsum,
    ThinPlateSpline,
    Url,
)

_any_ext = TypeAdapter(
    Annotated[
        Dataset
        | ViewConfiguration
        | BoundingBox
        | Segmentation
        | ValueRange
        | DerivedFrom
        | Mesh
        | Agglomerate
        | Connectome
        | SegmentIndex
        | Cumsum
        | ThinPlateSpline
        | Url,
        Field(discriminator="type"),
    ]
)


def validate(obj: JsonObject) -> JsonObject:
    """Validate an extension object and return its normalized JSON form."""
    return _any_ext.validate_python(obj).model_dump(mode="json")


def local_name(cls: type[BaseModel]) -> str:
    return cls.model_fields["type"].default.removeprefix(f"{EXT}#")


def json_schema() -> str:
    # `$defs` keys must be the types' local names, not the class names.
    schema = _any_ext.json_schema()
    for cls in ALL_TYPES:
        schema["$defs"][local_name(cls)] = schema["$defs"].pop(cls.__name__)
    text = json.dumps(schema)
    for cls in ALL_TYPES:
        text = text.replace(f'"#/$defs/{cls.__name__}"', f'"#/$defs/{local_name(cls)}"')
    schema = json.loads(text)
    schema["$defs"] = dict(sorted(schema["$defs"].items()))
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URL,
        "title": "OME-Zarr RFC-8 WEBKNOSSOS extension",
        **schema,
    }
    return json.dumps(schema, indent=2) + "\n"
