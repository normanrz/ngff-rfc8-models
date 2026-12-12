"""The ``https://omezarr.webknossos.org/v1`` RFC-8 extension.

It holds the parts of a WEBKNOSSOS ``datasource-properties.json`` that core
RFC-8 cannot express. Every custom ``type`` is the extension id, ``#`` and a
local name. The local name is also the ``$defs`` key in the generated JSON
schema. The major version is part of the id, so a breaking change gets a new
id (``.../v2``); ``EXT_VERSION`` tracks compatible minor versions.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import MISSING, BaseModel, ConfigDict, Field, TypeAdapter

from .extensions import Extension, ExtensionManifestSchema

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


class BoundingBox(_Ext):
    top_left: tuple[int, int, int]
    width: int
    height: int
    depth: int


class AdditionalAxis(_Ext):
    name: str
    bounds: tuple[int, int]
    index: int


class Attachment(_Ext):
    name: str
    # relative to the multiscale's group, or an absolute URL
    path: str
    data_format: str


class EncodedSegmentId(_Ext):
    """A segment id too large for a JSON number, e.g. ``{"custom_json_encoding": "bigint", "value": "..."}``."""

    custom_json_encoding: str
    value: str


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


class Layer(_Ext):
    """On a multiscale: layer properties that differ from what the arrays imply.

    A reader derives each field from the highest-resolution array. That gives
    `bounding_box` (origin 0, size = array shape), `element_class` (from the
    data type), `num_channels` (length of the channel axis) and the
    `additional_axes` bounds (0 to the array shape). A field is present only
    when its value differs from the derived one. `null` means "explicitly
    absent".
    """

    type: Literal[f"{EXT}#layer"] = f"{EXT}#layer"
    bounding_box: BoundingBox | None | MISSING = MISSING
    element_class: str | None | MISSING = MISSING
    num_channels: int | None | MISSING = MISSING
    additional_axes: list[AdditionalAxis] | None | MISSING = MISSING
    channel_index: int | MISSING = MISSING


class Segmentation(_Ext):
    """On a multiscale: marks a segmentation (label) layer.

    Attachment paths are relative to the multiscale's group.
    """

    type: Literal[f"{EXT}#segmentation"] = f"{EXT}#segmentation"
    largest_segment_id: int | EncodedSegmentId | None | MISSING = MISSING
    mappings: list[str] | MISSING = MISSING
    # attachment kind (`meshes`, `segment_index`, ...) -> one or more attachments
    attachments: dict[str, Attachment | list[Attachment]] | MISSING = MISSING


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
    Layer,
    Segmentation,
    ThinPlateSpline,
    Url,
)

_any_ext = TypeAdapter(
    Annotated[
        Dataset
        | ViewConfiguration
        | Layer
        | Segmentation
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
