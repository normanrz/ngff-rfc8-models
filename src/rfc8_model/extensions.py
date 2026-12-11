from __future__ import annotations

from typing import Annotated, Literal

from pydantic import MISSING, AfterValidator, BaseModel, Field, StringConstraints

from .models import Name

Version = Annotated[str, StringConstraints(pattern=r"^[0-9]+(\.[0-9A-Za-z.+-]+)?$")]
NonEmpty = Annotated[str, StringConstraints(pattern="^.+$")]
# RFC 3986: scheme ":" hier-part, no whitespace
URI = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z][a-zA-Z0-9+.-]*:\S+$")]
URL = Annotated[str, StringConstraints(pattern=r"^https?://[^\s/?#]+[^\s]*$")]


class ExtensionManifestSchema(BaseModel):
    type: Literal["linkml", "jsonschema"] = "jsonschema"
    url: URL


class Extension(BaseModel):
    id: URI | str  # SHOULD be an absolute URI; unique within the manifest
    version: Version
    name: Name | MISSING = MISSING
    description: NonEmpty | MISSING = MISSING
    # Readers that don't support an `important` extension MUST warn. It does
    # not change how unknown types are handled; that's up to the extension point.
    important: bool | MISSING = MISSING  # default false
    homepage: URL | MISSING = MISSING
    schemas: Annotated[tuple[ExtensionManifestSchema, ...], Field(min_length=1)]


def _unique_ids(manifest: tuple[Extension, ...]) -> tuple[Extension, ...]:
    ids = [ext.id for ext in manifest]
    if len(ids) != len(set(ids)):
        raise ValueError("extension ids must be unique within the manifest")
    return manifest


ExtensionManifest = Annotated[tuple[Extension, ...], AfterValidator(_unique_ids)]
