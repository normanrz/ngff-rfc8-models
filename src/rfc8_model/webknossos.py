"""The ``https://omezarr.webknossos.org/v1/`` RFC-8 extension.

It holds the parts of a WEBKNOSSOS ``datasource-properties.json`` that core
RFC-8 cannot express. Every custom ``type`` is the extension id plus a local
name. The local name is also the ``$defs`` key in the generated JSON schema.
"""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from pydantic import MISSING, BaseModel, ConfigDict, Field, TypeAdapter

from .extensions import ExtensionManifest, ExtensionManifestSchema

EXT = "https://omezarr.webknossos.org/v1/"
EXT_VERSION = "1.0"
SCHEMA_URL = f"{EXT}schema.json"


def t(local: str) -> str:
    return f"{EXT}{local}"


MANIFEST = ExtensionManifest(
    id=EXT,
    version=EXT_VERSION,
    name="WEBKNOSSOS",
    description="WEBKNOSSOS dataset properties that core RFC-8 cannot express.",
    homepage="https://docs.webknossos.org/webknossos-py/spec/datasource_properties.html",
    schemas=[ExtensionManifestSchema(type="jsonschema", url=SCHEMA_URL)],
)

JsonObject = dict[str, Any]


class _Ext(BaseModel):
    model_config = ConfigDict(extra="forbid")


# --- traits ---------------------------------------------------------------


class Dataset(_Ext):
    """On the root collection: dataset-level properties that are not derivable."""

    type: Literal[f"{EXT}Dataset"] = f"{EXT}Dataset"
    # legacy `id` object of datasource-properties.json, kept verbatim
    id: JsonObject | MISSING = MISSING
    # only written when the dataset has no layers to carry the voxel size
    voxelSize: JsonObject | MISSING = MISSING


class ViewConfiguration(_Ext):
    """On a collection (dataset) or multiscale (layer): viewer defaults."""

    type: Literal[f"{EXT}ViewConfiguration"] = f"{EXT}ViewConfiguration"
    defaultViewConfiguration: JsonObject


class Layer(_Ext):
    """On a multiscale: layer properties that differ from what the arrays imply.

    A reader derives each field from the highest-resolution array. That gives
    `boundingBox` (origin 0, size = array shape), `elementClass` (from the
    data type), `numChannels` (length of the channel axis) and the
    `additionalAxes` bounds (0 to the array shape). A field is present only
    when its value differs from the derived one. `null` means "explicitly
    absent".
    """

    type: Literal[f"{EXT}Layer"] = f"{EXT}Layer"
    boundingBox: JsonObject | None | MISSING = MISSING
    elementClass: str | None | MISSING = MISSING
    numChannels: int | None | MISSING = MISSING
    additionalAxes: list[JsonObject] | None | MISSING = MISSING
    channelIndex: int | MISSING = MISSING


class Segmentation(_Ext):
    """On a multiscale: marks a segmentation (label) layer.

    Attachment paths are relative to the multiscale's group.
    """

    type: Literal[f"{EXT}Segmentation"] = f"{EXT}Segmentation"
    largestSegmentId: int | JsonObject | None | MISSING = MISSING
    mappings: list[str] | MISSING = MISSING
    attachments: JsonObject | MISSING = MISSING


# --- coordinate transformations ------------------------------------------


class ThinPlateSpline(_Ext):
    """Landmark-based thin plate spline warp, in physical units of input/output."""

    model_config = ConfigDict(extra="allow")  # input/output/name from core
    type: Literal[f"{EXT}ThinPlateSpline"] = f"{EXT}ThinPlateSpline"
    correspondences: JsonObject


# --- reference locators ---------------------------------------------------


class Url(_Ext):
    """An absolute URL (e.g. https://, s3://, gs://), as the first pipeline step."""

    type: Literal[f"{EXT}Url"] = f"{EXT}Url"
    url: str


class Zarr2(_Ext):
    type: Literal[f"{EXT}Zarr2"] = f"{EXT}Zarr2"


class Wkw(_Ext):
    type: Literal[f"{EXT}Wkw"] = f"{EXT}Wkw"


class N5(_Ext):
    type: Literal[f"{EXT}N5"] = f"{EXT}N5"


class NeuroglancerPrecomputed(_Ext):
    type: Literal[f"{EXT}NeuroglancerPrecomputed"] = f"{EXT}NeuroglancerPrecomputed"


ALL_TYPES = (
    Dataset,
    ViewConfiguration,
    Layer,
    Segmentation,
    ThinPlateSpline,
    Url,
    Zarr2,
    Wkw,
    N5,
    NeuroglancerPrecomputed,
)

# WEBKNOSSOS dataFormat -> format locator type (zarr3 uses the core `zarr` locator)
FORMAT_LOCATORS = {
    "zarr": Zarr2,
    "wkw": Wkw,
    "n5": N5,
    "neuroglancerPrecomputed": NeuroglancerPrecomputed,
}

_any_ext = TypeAdapter(
    Annotated[
        Dataset
        | ViewConfiguration
        | Layer
        | Segmentation
        | ThinPlateSpline
        | Url
        | Zarr2
        | Wkw
        | N5
        | NeuroglancerPrecomputed,
        Field(discriminator="type"),
    ]
)


def validate(obj: JsonObject) -> JsonObject:
    """Validate an extension object and return its normalized JSON form."""
    return _any_ext.validate_python(obj).model_dump(mode="json")


def json_schema() -> str:
    schema = _any_ext.json_schema()
    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": SCHEMA_URL,
        "title": "OME-Zarr RFC-8 WEBKNOSSOS extension",
        **schema,
    }
    return json.dumps(schema, indent=2) + "\n"
