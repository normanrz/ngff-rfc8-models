"""Convert WEBKNOSSOS ``datasource-properties.json`` <-> OME-Zarr RFC-8 metadata.

Layout (both directions operate on the same dataset directory)::

    dataset/
      datasource-properties.json   <- WEBKNOSSOS
      zarr.json                    <- RFC-8 collection, one node reference per layer
      color/
        zarr.json                  <- RFC-8 multiscale (the layer)
        1/zarr.json, 2-2-1/...     <- the mag arrays (untouched)

Mapping:

* dataset -> ``collection`` node. Layers are ``multiscale`` node references
  (``./<layer>``). The dataset's voxel space is a ``scene`` trait. Each layer's
  ``coordinateTransformations`` go into the scene as transforms from the
  layer's physical coordinate system to the shared ``dataset.physical`` system.
* layer -> ``multiscale`` node. The array axis order (``axisOrder`` +
  ``additionalAxes``) becomes the coordinate system's axes. ``scale`` (voxel
  size) becomes the multiscale's scale transformation. Each mag becomes a
  ``data`` entry with a ``scale`` downsampling transformation.
* Only ``zarr3`` layers are converted. Layers in other data formats (WKW,
  Zarr 2, N5, Neuroglancer precomputed) are dropped with a warning.
* Everything else goes into ``https://omezarr.webknossos.org/v1`` traits and
  types (see ``webknossos.py``). The element class, channel count and
  additional axes are always taken from the mag-1 array's ``zarr.json``; a
  layer whose values differ from it is rejected. A bounding box smaller than
  the array is kept in a ``bounding_box`` trait, as ZEP 12 style
  ``inclusive_min``/``exclusive_max`` over all array dimensions.

WEBKNOSSOS affine matrices and thin plate spline landmarks are in voxel
coordinates (mag 1). They are converted to physical units for RFC-8.
"""

from __future__ import annotations

import argparse
import copy
import difflib
import json
import math
import posixpath
import re
import sys
import urllib.request
import warnings
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .aux import VERSION, OmeAttributes
from .webknossos import ATTACHMENTS, EXT, MANIFEST, t
from .webknossos import json_schema as ext_json_schema
from .webknossos import validate as validate_ext

Json = dict[str, Any]
Reader = Callable[[str], Json | None]  # dataset-relative path -> parsed JSON or None

PROPERTIES = "datasource-properties.json"
DATASET = "dataset"
DATASET_CS = f"{DATASET}.physical"
DEFAULT_AXES = ["c", "x", "y", "z"]
SPACE = ("x", "y", "z")

DTYPE_TO_ELEMENT_CLASS = {
    "uint8": "uint8",
    "uint16": "uint16",
    "uint32": "uint32",
    "uint64": "uint64",
    "int8": "int8",
    "int16": "int16",
    "int32": "int32",
    "int64": "int64",
    "float32": "float",
    "float64": "double",
}

_URL = re.compile(r"^[a-zA-Z][a-zA-Z0-9+.-]*://")
_ID_UNSAFE = re.compile(r"[^a-zA-Z0-9\-_.]")


# --------------------------------------------------------------------------
# small helpers
# --------------------------------------------------------------------------


def _norm_rel(path: str) -> str:
    """Normalize a relative path to the ``./a/b`` or ``../a`` form."""
    if _URL.match(path):
        return path
    p = posixpath.normpath(path)
    return p if p.startswith("..") or p == "." else f"./{p}"


def _relative_to(path: str, base_dir: str) -> str:
    """Rebase a dataset-relative ``path`` onto ``base_dir`` (also dataset-relative)."""
    if _URL.match(path):
        return path
    return _norm_rel(posixpath.relpath(posixpath.normpath(path), base_dir))


def _join(base_dir: str, path: str) -> str:
    if _URL.match(path):
        return path
    return _norm_rel(posixpath.join(base_dir, path))


def _clean(v: float) -> float | int:
    """Undo float noise from voxel <-> physical conversions."""
    r = float(f"{v:.12g}")
    return int(r) if r.is_integer() else r


def _mag_name(mag: list[int]) -> str:
    return str(mag[0]) if len(set(mag)) == 1 else "-".join(map(str, mag))


def _safe_id(name: str, taken: set[str]) -> str:
    base = _ID_UNSAFE.sub("_", name) or "layer"
    ident, i = base, 1
    while ident in taken or ident in (DATASET, DATASET_CS):
        ident, i = f"{base}_{i}", i + 1
    taken.add(ident)
    return ident


def _id_ref(ident: str, *, via: str | None = None) -> Json:
    steps: list[Json] = [{"type": "id", "id": ident}]
    if via is not None:
        steps.insert(0, {"type": "zarr", "path": via})
    return {"steps": steps}


def _ref_id(ref: Json) -> str:
    last = ref["steps"][-1]
    if last["type"] != "id":
        raise ValueError(f"expected a locator ending in an `id` step, got {ref}")
    return last["id"]


def _ref_via(ref: Json) -> str | None:
    head = ref["steps"][0]
    return head.get("path") if head["type"] == "zarr" and len(ref["steps"]) > 1 else None


def _traits(node: Json) -> dict[str, Json]:
    """Traits by type; extension traits with WEBKNOSSOS (camelCase) keys."""
    return {
        tr["type"]: _wk(tr) if tr["type"].startswith(f"{EXT}#") else tr
        for tr in node.get("traits", [])
    }


def _ome_doc(ome: Json) -> Json:
    """Validate ``ome`` against the RFC-8 model and return its JSON form."""
    return OmeAttributes.model_validate(ome).model_dump(mode="json")


def _zarr_group(ome: Json) -> Json:
    ome = {"version": VERSION, **ome}
    return {"zarr_format": 3, "node_type": "group", "attributes": {"ome": _ome_doc(ome)}}


# --------------------------------------------------------------------------
# WEBKNOSSOS normalization (the canonical form both directions agree on)
# --------------------------------------------------------------------------


def layer_axes(layer: Json) -> list[str]:
    """Names of the array dimensions, in array order."""
    add = layer.get("additionalAxes") or []
    order = (layer["mags"][0].get("axisOrder") if layer["mags"] else None) or {}
    if order:
        slots = {**order, **{a["name"]: a["index"] for a in add}}
        n = max(slots.values()) + 1
        names: list[str | None] = [None] * n
        for name, idx in slots.items():
            names[idx] = name
        if None in names:
            raise ValueError(f"layer {layer['name']}: axisOrder leaves gaps: {slots}")
        return names  # type: ignore[return-value]
    n = 4 + len(add)
    names = [None] * n
    for a in add:
        names[a["index"]] = a["name"]
    rest = iter(DEFAULT_AXES)
    return [nm if nm is not None else next(rest) for nm in names]  # type: ignore[misc]


def _is_zarr3(layer: Json) -> bool:
    return layer.get("dataFormat") == "zarr3"


MAX_SAFE_INT = 2**53 - 1


def _parse_int(value: int | Json) -> int:
    """WEBKNOSSOS integer, possibly ``{"customJsonEncoding": "bigint", "value": "..."}``."""
    if isinstance(value, dict):
        if value.get("customJsonEncoding") != "bigint":
            raise ValueError(f"unsupported integer encoding {value}")
        return int(value["value"])
    return value


def _wk_int(value: int) -> int | Json:
    if value > MAX_SAFE_INT:
        return {"customJsonEncoding": "bigint", "value": str(value)}
    return value


def normalize_wk(props: Json) -> Json:
    """Canonical form of a datasource-properties.json.

    * legacy ``scale`` array -> ``{"factor", "unit": "nanometer"}``
    * layers that are not ``zarr3`` are dropped
    * mag ``path`` is filled in and normalized to ``./...``
    * ``axisOrder`` is present on every mag iff the axes are not ``c,x,y,z``
    * ``channelIndex: 0``, empty ``coordinateTransformations`` and nulls are dropped
    * ``numChannels`` defaults to 1
    * ``elementClass: uint24`` (packed RGB) -> ``uint8`` with 3 channels
    * ``mappings`` are dropped
    * ``largestSegmentId`` is a number, or a bigint object above 2**53 - 1
    """
    p = copy.deepcopy(props)
    p.setdefault("version", 1)
    if isinstance(p["scale"], list):
        p["scale"] = {"factor": p["scale"], "unit": "nanometer"}
    p["dataLayers"] = [layer for layer in p["dataLayers"] if _is_zarr3(layer)]
    for layer in p["dataLayers"]:
        for key in [k for k, v in layer.items() if v is None]:
            del layer[key]
        if not layer.get("coordinateTransformations"):
            layer.pop("coordinateTransformations", None)
        layer.setdefault("numChannels", 1)
        layer.pop("mappings", None)
        if "largestSegmentId" in layer:
            layer["largestSegmentId"] = _wk_int(_parse_int(layer["largestSegmentId"]))
        if layer.get("elementClass") == "uint24":
            layer["elementClass"] = "uint8"
            layer["numChannels"] = 3
        axes = layer_axes(layer) if layer["mags"] else DEFAULT_AXES
        for mag in layer["mags"]:
            mag["path"] = _norm_rel(
                mag.get("path") or f"./{layer['name']}/{_mag_name(mag['mag'])}"
            )
            if mag.get("channelIndex") == 0:
                del mag["channelIndex"]
            mag.pop("axisOrder", None)
            if axes != DEFAULT_AXES:
                mag["axisOrder"] = {a: i for i, a in enumerate(axes) if a in ("c", *SPACE)}
        att = layer.get("attachments")
        if att:
            for v in att.values():
                for a in v if isinstance(v, list) else [v]:
                    a["path"] = _norm_rel(a["path"])
    for key in [k for k, v in p.items() if v is None]:
        del p[key]
    return p


# --------------------------------------------------------------------------
# values derivable from array metadata
# --------------------------------------------------------------------------


def _array_meta(read: Reader, path: str) -> Json | None:
    meta = read(f"{path.rstrip('/')}/zarr.json")
    return meta if meta and meta.get("node_type") == "array" else None


def derive(layer: Json, axes: list[str], read: Reader) -> Json:
    """Layer fields implied by the mag-1 array's zarr.json."""
    where = f"layer {layer['name']}"
    mag1 = next((m for m in layer["mags"] if all(f == 1 for f in m["mag"])), None)
    if mag1 is None:
        raise ValueError(f"{where}: no mag 1 to read the layer's properties from")
    meta = _array_meta(read, mag1["path"])
    if meta is None:
        raise ValueError(f"{where}: cannot read array metadata at {mag1['path']}")
    shape = meta["shape"]
    if len(shape) != len(axes):
        raise ValueError(f"{where}: array has {len(shape)} dimensions, expected axes {axes}")
    if meta.get("data_type") not in DTYPE_TO_ELEMENT_CLASS:
        raise ValueError(f"{where}: unsupported data type {meta.get('data_type')!r}")
    out: Json = {
        "boundingBox": {
            "topLeft": [0, 0, 0],
            "width": shape[axes.index("x")],
            "height": shape[axes.index("y")],
            "depth": shape[axes.index("z")],
        },
        "elementClass": DTYPE_TO_ELEMENT_CLASS[meta["data_type"]],
        "numChannels": shape[axes.index("c")] if "c" in axes else 1,
        "shape": shape,
    }
    extra = [(i, a) for i, a in enumerate(axes) if a not in ("c", *SPACE)]
    if extra:
        out["additionalAxes"] = [
            {"name": a, "bounds": [0, shape[i]], "index": i} for i, a in extra
        ]
    return out


# Must match the array; WEBKNOSSOS values that differ are rejected.
DERIVED = ("elementClass", "numChannels", "additionalAxes")
_SIZES = ("width", "height", "depth")


def _bbox_to_bounds(bbox: Json, axes: list[str], shape: list[int]) -> Json:
    """WEBKNOSSOS bounding box -> ZEP 12 style bounds over all array dimensions."""
    lo, hi = [0] * len(shape), list(shape)
    for a, top, size in zip(SPACE, bbox["topLeft"], _SIZES):
        i = axes.index(a)
        lo[i], hi[i] = top, top + bbox[size]
    return {"inclusive_min": lo, "exclusive_max": hi}


def _bounds_to_bbox(bounds: Json, axes: list[str], shape: list[int], where: str) -> Json:
    lo, hi = bounds["inclusive_min"], bounds["exclusive_max"]
    if len(lo) != len(axes):
        raise ValueError(f"{where}: bounding_box has {len(lo)} dimensions, expected {len(axes)}")
    for i, a in enumerate(axes):
        if a not in SPACE and (lo[i], hi[i]) != (0, shape[i]):
            raise ValueError(f"{where}: bounding_box can only restrict x, y and z, not {a}")
    idx = [axes.index(a) for a in SPACE]
    return {
        "topLeft": [lo[i] for i in idx],
        **{size: hi[i] - lo[i] for size, i in zip(_SIZES, idx)},
    }


# Extension objects use snake_case keys, WEBKNOSSOS uses camelCase. These are
# copied without converting their keys (they contain layer names).
VERBATIM = {"defaultViewConfiguration", "default_view_configuration"}


def _snake(key: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", "_", key).lower()


def _camel(key: str) -> str:
    head, *rest = key.split("_")
    return head + "".join(w[:1].upper() + w[1:] for w in rest)


def _rekey(obj: Any, fn: Callable[[str], str]) -> Any:
    if isinstance(obj, dict):
        return {fn(k): v if k in VERBATIM else _rekey(v, fn) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_rekey(v, fn) for v in obj]
    return obj


def _ext(wk: Json) -> Json:
    """Extension object from WEBKNOSSOS-keyed fields, validated."""
    return validate_ext(_rekey(wk, _snake))


def _wk(ext: Json) -> Json:
    """WEBKNOSSOS-keyed fields of an extension object."""
    return _rekey(ext, _camel)


# --------------------------------------------------------------------------
# coordinate transformations (WK voxel space <-> RFC-8 physical space)
# --------------------------------------------------------------------------


def _wk_to_ome_transform(tr: Json, s: list[float]) -> Json:
    if tr["type"] == "affine":
        m = tr["matrix"]
        if [_clean(v) for v in m[3]] != [0, 0, 0, 1]:
            raise ValueError("affine matrix must have [0, 0, 0, 1] as last row")
        affine = [
            [_clean(s[i] * m[i][j] / s[j]) for j in range(3)] + [_clean(s[i] * m[i][3])]
            for i in range(3)
        ]
        return {"type": "affine", "affine": affine}
    if tr["type"] == "thin_plate_spline":
        c = tr["correspondences"]
        to_phys = lambda pts: [[_clean(p[i] * s[i]) for i in range(3)] for p in pts]  # noqa: E731
        return {
            "type": t("thin_plate_spline"),
            "correspondences": {"source": to_phys(c["source"]), "target": to_phys(c["target"])},
        }
    raise ValueError(f"unsupported WEBKNOSSOS transformation {tr['type']!r}")


def _ome_to_wk_transform(tr: Json, s: list[float]) -> Json:
    if tr["type"] == "affine":
        a = tr["affine"]
        matrix = [
            [_clean(a[i][j] * s[j] / s[i]) for j in range(3)] + [_clean(a[i][3] / s[i])]
            for i in range(3)
        ]
        return {"type": "affine", "matrix": [*matrix, [0, 0, 0, 1]]}
    if tr["type"] == t("thin_plate_spline"):
        c = tr["correspondences"]
        to_vox = lambda pts: [[_clean(p[i] / s[i]) for i in range(3)] for p in pts]  # noqa: E731
        return {
            "type": "thin_plate_spline",
            "correspondences": {"source": to_vox(c["source"]), "target": to_vox(c["target"])},
        }
    raise ValueError(f"unsupported RFC-8 transformation {tr['type']!r} for WEBKNOSSOS")


# --------------------------------------------------------------------------
# WEBKNOSSOS -> RFC-8
# --------------------------------------------------------------------------


def _locator(path: str, layer_dir: str) -> Json:
    rel = _relative_to(path, layer_dir)
    if _URL.match(rel):
        return {"steps": [{"type": t("url"), "url": rel}, {"type": "zarr"}]}
    if rel.startswith(".."):
        # a `zarr` step can't navigate upwards
        return {"steps": [{"type": "relative", "path": rel}, {"type": "zarr"}]}
    return {"steps": [{"type": "zarr", "path": rel}]}


def _axis(name: str, unit: str) -> Json:
    if name in SPACE:
        return {"type": "space", "name": name, "unit": unit}
    if name == "c":
        return {"type": "channel", "name": name}
    if name == "t":
        return {"type": "time", "name": name}
    return {"type": "index", "name": name}


# node type -> (WEBKNOSSOS attachment key, whether the key holds a list)
ATTACHMENT_TYPES = {
    cls.model_fields["type"].default: (key, is_list) for key, (cls, is_list) in ATTACHMENTS.items()
}


def _attachment_locator(path: str, data_format: str) -> Json:
    """Locator for a dataset-relative attachment path, from the root document."""
    if _URL.match(path):
        steps: list[Json] = [{"type": t("url"), "url": path}]
    elif data_format == "zarr3" and not path.startswith(".."):
        return {"steps": [{"type": "zarr", "path": path}]}
    else:
        steps = [{"type": "relative", "path": path}]
    if data_format == "zarr3":
        steps.append({"type": "zarr"})
    return {"steps": steps}


def _attachment_path(locator: Json) -> str:
    head = locator["steps"][0]
    if head["type"] == t("url"):
        return head["url"]
    if head["type"] in ("zarr", "relative"):
        return _norm_rel(head["path"])
    raise ValueError(f"unsupported attachment locator {locator}")


def _attachment_nodes(key: str, entries: Json | list[Json], layer_id: str, taken: set[str]) -> list[Json]:
    """One custom node per attachment, derived from the layer's node reference."""
    if key not in ATTACHMENTS:
        raise ValueError(f"layer {layer_id}: unknown attachment kind {key!r}")
    cls, is_list = ATTACHMENTS[key]
    nodes = []
    for a in entries if is_list else [entries]:
        nodes.append(
            _ext(
                {
                    "type": cls.model_fields["type"].default,
                    "id": _safe_id(f"{layer_id}.{_snake(key)}.{a['name']}", taken),
                    "name": a["name"],
                    "dataFormat": a["dataFormat"],
                    "data": _attachment_locator(a["path"], a["dataFormat"]),
                    "traits": [_ext({"type": t("derived_from"), "source": _id_ref(layer_id)})],
                }
            )
        )
    return nodes


def wk_to_ome(props: Json, read: Reader) -> dict[str, Json]:
    """Return ``{dataset-relative path: zarr.json document}``."""
    for layer in props["dataLayers"]:
        if not _is_zarr3(layer):
            warnings.warn(
                f"layer {layer['name']}: dropping dataFormat {layer.get('dataFormat')!r} "
                "(only zarr3 is supported)",
                stacklevel=2,
            )
        if layer.get("mappings"):
            warnings.warn(f"layer {layer['name']}: dropping mappings", stacklevel=2)
    p = normalize_wk(props)
    voxel = p["scale"]
    s = list(voxel["factor"])
    taken: set[str] = set()
    docs: dict[str, Json] = {}
    refs: list[Json] = []
    attachments: list[Json] = []
    scene: list[Json] = []

    for layer in p["dataLayers"]:
        name = layer["name"]
        node_id = _safe_id(name, taken)
        cs_id = f"{node_id}.physical"
        layer_dir = name
        axes = layer_axes(layer)
        traits: list[Json] = []

        derived = derive(layer, axes, read)
        for key in DERIVED:
            if layer.get(key) != derived.get(key):
                raise ValueError(
                    f"layer {name}: {key} {layer.get(key)!r} differs from the array "
                    f"({derived.get(key)!r}); this cannot be represented"
                )
        if any("channelIndex" in m for m in layer["mags"]):
            raise ValueError(f"layer {name}: channelIndex cannot be represented")
        if layer["boundingBox"] != derived["boundingBox"]:
            bounds = _bbox_to_bounds(layer["boundingBox"], axes, derived["shape"])
            traits.append(_ext({"type": t("bounding_box"), **bounds}))
        if layer["category"] == "segmentation":
            traits.append(_ext({"type": t("segmentation")}))
        elif layer["category"] != "color":
            raise ValueError(f"layer {name}: unknown category {layer['category']!r}")
        if "largestSegmentId" in layer:
            value = _parse_int(layer["largestSegmentId"])
            traits.append(_ext({"type": t("value_range"), "max": value}))
        for key, entries in (layer.get("attachments") or {}).items():
            attachments += _attachment_nodes(key, entries, node_id, taken)
        if layer.get("defaultViewConfiguration"):
            traits.append(
                _ext(
                    {
                        "type": t("view_configuration"),
                        "defaultViewConfiguration": layer["defaultViewConfiguration"],
                    }
                )
            )

        arrays = []
        for mag in layer["mags"]:
            factors = dict(zip(SPACE, mag["mag"]))
            arrays.append(
                {
                    "name": _mag_name(mag["mag"]),
                    "ref": _locator(mag["path"], layer_dir),
                    "downsampling_transformations": [
                        {"type": "scale", "scale": [float(factors.get(a, 1)) for a in axes]}
                    ],
                }
            )

        multiscale: Json = {
            "type": "multiscale",
            "id": node_id,
            "name": name,
            "coordinate_systems": [
                {
                    "type": "coordinate_system",
                    "id": cs_id,
                    "name": "physical",
                    "axes": [_axis(a, voxel["unit"]) for a in axes],
                }
            ],
            "coordinate_transformations": [
                {
                    "type": "scale",
                    "scale": [float(s[SPACE.index(a)]) if a in SPACE else 1.0 for a in axes],
                    # the array space of the multiscale's highest-resolution array
                    "input": _id_ref(node_id),
                    "output": _id_ref(cs_id),
                }
            ],
            "data": arrays,
        }
        if traits:
            multiscale["traits"] = traits
        docs[posixpath.join(layer_dir, "zarr.json")] = _zarr_group(
            {
                "content": multiscale,
                **({"extension_manifest": [MANIFEST.model_dump(mode="json")]} if traits else {}),
            }
        )
        refs.append(
            {
                "type": "multiscale",
                "id": node_id,
                "name": name,
                "ref": {"steps": [{"type": "zarr", "path": f"./{layer_dir}"}]},
            }
        )

        src, dst = _id_ref(cs_id, via=f"./{layer_dir}"), _id_ref(DATASET_CS)
        wk_trs = layer.get("coordinateTransformations") or []
        ome_trs = [_wk_to_ome_transform(tr, s) for tr in wk_trs]
        if not ome_trs:
            scene.append({"type": "identity", "input": src, "output": dst})
        elif len(ome_trs) == 1:
            scene.append({**ome_trs[0], "input": src, "output": dst})
        else:
            scene.append({"type": "sequence", "transformations": ome_trs, "input": src, "output": dst})

    dataset_trait: Json = {"type": t("dataset"), "id": p["id"]}
    if not p["dataLayers"]:
        dataset_trait["voxelSize"] = voxel
    root_traits: list[Json] = [
        {
            "type": "scene",
            "coordinate_systems": [
                {
                    "type": "coordinate_system",
                    "id": DATASET_CS,
                    "name": "physical",
                    "axes": [_axis(a, voxel["unit"]) for a in SPACE],
                }
            ],
            "coordinate_transformations": scene,
        },
        _ext(dataset_trait),
    ]
    if p.get("defaultViewConfiguration"):
        root_traits.append(
            _ext(
                {"type": t("view_configuration"), "defaultViewConfiguration": p["defaultViewConfiguration"]}
            )
        )
    docs["zarr.json"] = _zarr_group(
        {
            "content": {
                "type": "collection",
                "id": DATASET,
                "name": p["id"]["name"],
                "nodes": refs + attachments,
                "traits": root_traits,
            },
            "extension_manifest": [MANIFEST.model_dump(mode="json")],
        }
    )
    return docs


# --------------------------------------------------------------------------
# RFC-8 -> WEBKNOSSOS
# --------------------------------------------------------------------------


def _read_ome(read: Reader, path: str) -> Json:
    doc = read(path)
    if doc is None:
        raise FileNotFoundError(path)
    ome = (doc.get("attributes") or {}).get("ome")
    if ome is None:
        raise ValueError(f"{path}: no attributes.ome")
    ome = _ome_doc(ome)
    for ext in ome.get("extension_manifest") or []:
        if ext["id"] == EXT and not ext["version"].startswith("1."):
            raise ValueError(f"{path}: unsupported {EXT} version {ext['version']}")
    return ome["content"]


def _parse_locator(ref: Json, layer_dir: str) -> str:
    """Return the dataset-relative path of a Zarr 3 array locator."""
    steps = ref["steps"]
    if len(steps) == 1 and steps[0]["type"] == "zarr" and "path" in steps[0]:
        return _join(layer_dir, steps[0]["path"])
    if len(steps) == 2 and steps[1] == {"type": "zarr"}:
        head = steps[0]
        if head["type"] == t("url"):
            return head["url"]
        if head["type"] == "relative":
            return _join(layer_dir, head["path"])
    raise ValueError(f"unsupported array locator {ref}")


def ome_to_wk(read: Reader) -> Json:
    root = _read_ome(read, "zarr.json")
    if root["type"] != "collection":
        raise ValueError("root node must be a collection")
    rtraits = _traits(root)
    dataset_trait = rtraits.get(t("dataset"), {})
    scene_trait = rtraits.get("scene")

    layers: list[Json] = []
    scales: list[Json] = []
    dirs: dict[str, int] = {}  # layer dir (./name) -> index in layers
    ids: dict[str, int] = {}  # node reference id -> index in layers
    attachment_nodes: list[Json] = []
    for ref in root["nodes"]:
        if ref["type"] in ATTACHMENT_TYPES:
            attachment_nodes.append(ref)
            continue
        if ref["type"] != "multiscale" or "ref" not in ref:
            raise ValueError(f"only multiscale node references are supported, got {ref['type']}")
        (loc,) = ref["ref"]["steps"]
        if loc["type"] != "zarr":
            raise ValueError(f"unsupported node locator {loc}")
        layer_dir = posixpath.normpath(loc["path"])
        node = _read_ome(read, posixpath.join(layer_dir, "zarr.json"))
        traits = _traits(node)

        (ct,) = node["coordinate_transformations"]
        cs = next(c for c in node["coordinate_systems"] if c["id"] == _ref_id(ct["output"]))
        if ct["type"] != "scale" or ct["input"] != _id_ref(node["id"]):
            raise ValueError(f"{layer_dir}: expected a scale transform from the multiscale")
        axes = [a["name"] for a in cs["axes"]]
        units = {a.get("unit") for a in cs["axes"] if a["type"] == "space"}
        if len(units) != 1 or set(SPACE) - set(axes):
            raise ValueError(f"{layer_dir}: need x, y, z space axes with one unit")
        scales.append(
            {"factor": [ct["scale"][axes.index(a)] for a in SPACE], "unit": units.pop()}
        )

        name = ref.get("name") or node.get("name") or posixpath.basename(layer_dir)
        # read raw: its snake_case keys aren't WEBKNOSSOS keys
        bbox = next((tr for tr in node.get("traits", []) if tr["type"] == t("bounding_box")), None)
        seg = traits.get(t("segmentation"))
        mags = []
        for arr in node["data"]:
            path = _parse_locator(arr["ref"], layer_dir)
            (ds,) = [d for d in arr["downsampling_transformations"] if d["type"] == "scale"]
            mag: Json = {"mag": [round(ds["scale"][axes.index(a)]) for a in SPACE], "path": path}
            if axes != DEFAULT_AXES:
                mag["axisOrder"] = {a: i for i, a in enumerate(axes) if a in ("c", *SPACE)}
            mags.append(mag)

        layer: Json = {
            "name": name,
            "category": "segmentation" if seg is not None else "color",
            "dataFormat": "zarr3",
            "mags": mags,
        }
        derived = derive(layer, axes, read)
        layer["boundingBox"] = (
            _bounds_to_bbox(bbox, axes, derived["shape"], layer_dir) if bbox else derived["boundingBox"]
        )
        for key in DERIVED:
            if key in derived:
                layer[key] = derived[key]
        vmax = traits.get(t("value_range"), {}).get("max")
        if vmax is not None:
            if not isinstance(vmax, int):
                raise ValueError(f"{layer_dir}: value_range max {vmax!r} is not an integer")
            layer["largestSegmentId"] = _wk_int(vmax)
        if t("view_configuration") in traits:
            layer["defaultViewConfiguration"] = traits[t("view_configuration")]["defaultViewConfiguration"]
        dirs[f"./{layer_dir}"] = len(layers)
        ids[ref["id"]] = len(layers)
        layers.append(layer)

    for node in attachment_nodes:
        key, is_list = ATTACHMENT_TYPES[node["type"]]
        (src,) = [tr["source"] for tr in node.get("traits", []) if tr["type"] == t("derived_from")]
        if _ref_id(src) not in ids:
            raise ValueError(f"attachment {node['id']}: derived from unknown layer {_ref_id(src)!r}")
        entry = {
            "name": node["name"],
            "path": _attachment_path(node["data"]),
            "dataFormat": node["data_format"],
        }
        att = layers[ids[_ref_id(src)]].setdefault("attachments", {})
        if is_list:
            att.setdefault(key, []).append(entry)
        else:
            att[key] = entry

    if scales:
        voxel = scales[0]
        if any(sc != voxel for sc in scales[1:]):
            raise ValueError(f"layers disagree on voxel size: {scales}")
    elif "voxelSize" in dataset_trait:
        voxel = dataset_trait["voxelSize"]
    else:
        raise ValueError("cannot determine voxel size")

    if scene_trait:
        for tr in scene_trait["coordinate_transformations"]:
            if _ref_id(tr["output"]) != DATASET_CS:
                raise ValueError(f"scene transform must target {DATASET_CS!r}")
            idx = dirs[_norm_rel(_ref_via(tr["input"]) or "")]
            parts = tr["transformations"] if tr["type"] == "sequence" else [tr]
            wk_trs = [
                _ome_to_wk_transform(p, voxel["factor"]) for p in parts if p["type"] != "identity"
            ]
            if wk_trs:
                layers[idx]["coordinateTransformations"] = wk_trs

    props: Json = {
        "version": 1,
        "id": dataset_trait.get("id", {"name": root.get("name", root["id"]), "team": ""}),
        "scale": voxel,
        "dataLayers": layers,
    }
    if t("view_configuration") in rtraits:
        props["defaultViewConfiguration"] = rtraits[t("view_configuration")]["defaultViewConfiguration"]
    return props


# --------------------------------------------------------------------------
# filesystem / CLI
# --------------------------------------------------------------------------


def fs_reader(root: Path) -> Reader:
    """Read dataset-relative paths from ``root``, and http(s) URLs over the network."""

    def read(rel: str) -> Json | None:
        if _URL.match(rel):
            if not rel.startswith(("http://", "https://")):
                return None  # s3://, gs://, ... would need credentials
            try:
                with urllib.request.urlopen(rel, timeout=30) as resp:
                    return json.load(resp)
            except (OSError, ValueError):
                return None
        p = root / rel
        return json.loads(p.read_text()) if p.is_file() else None

    return read


def overlay(read: Reader, docs: dict[str, Json]) -> Reader:
    norm = {posixpath.normpath(k): v for k, v in docs.items()}
    return lambda rel: norm.get(posixpath.normpath(rel)) or read(rel)


def _merge_zarr_json(existing: Json | None, new: Json) -> Json:
    if not existing:
        return new
    if existing.get("node_type") != "group":
        raise ValueError("refusing to overwrite a non-group zarr.json")
    merged = copy.deepcopy(existing)
    merged.setdefault("attributes", {})["ome"] = new["attributes"]["ome"]
    return merged


def _dump(obj: Json) -> str:
    return json.dumps(obj, indent=2) + "\n"


def _diff(a: Json, b: Json, a_name: str, b_name: str) -> str:
    return "".join(
        difflib.unified_diff(
            _dump(a).splitlines(True), _dump(b).splitlines(True), a_name, b_name
        )
    )


def _close(a: Any, b: Any) -> bool:
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_close, a, b))
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return a == b


def roundtrip(root: Path) -> list[str]:
    """Check WK -> OME -> WK and OME -> WK -> OME. Return a list of failures."""
    read = fs_reader(root)
    props = read(PROPERTIES)
    if props is None:
        raise FileNotFoundError(root / PROPERTIES)
    failures = []

    ome1 = wk_to_ome(props, read)
    wk1 = ome_to_wk(overlay(read, ome1))
    if not _close(normalize_wk(props), wk1):
        failures.append(
            "WK -> OME -> WK differs:\n" + _diff(normalize_wk(props), wk1, "input (normalized)", "roundtrip")
        )
    ome2 = wk_to_ome(wk1, read)
    for path in sorted(ome1.keys() | ome2.keys()):
        a, b = ome1.get(path, {}), ome2.get(path, {})
        if not _close(a, b):
            failures.append(f"OME -> WK -> OME differs in {path}:\n" + _diff(a, b, "ome", "roundtrip"))
    return failures


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, help_ in [
        ("wk2ome", "write RFC-8 zarr.json files from datasource-properties.json"),
        ("ome2wk", "write datasource-properties.json from RFC-8 zarr.json files"),
        ("roundtrip", "check both directions in memory (writes nothing)"),
    ]:
        sp = sub.add_parser(cmd, help=help_)
        sp.add_argument("dataset", type=Path)
        if cmd != "roundtrip":
            sp.add_argument("--dry-run", action="store_true", help="print instead of writing")
    sub.add_parser("schema", help="print the extension's JSON schema")
    args = ap.parse_args(argv)

    if args.cmd == "schema":
        sys.stdout.write(ext_json_schema())
        return 0

    root: Path = args.dataset
    read = fs_reader(root)
    if args.cmd == "wk2ome":
        props = read(PROPERTIES)
        if props is None:
            ap.error(f"{root / PROPERTIES} not found")
        for rel, doc in wk_to_ome(props, read).items():
            out = _merge_zarr_json(read(rel), doc)
            if args.dry_run:
                print(f"--- {rel}\n{_dump(out)}")
            else:
                (root / rel).parent.mkdir(parents=True, exist_ok=True)
                (root / rel).write_text(_dump(out))
                print(f"wrote {root / rel}", file=sys.stderr)
    elif args.cmd == "ome2wk":
        props = ome_to_wk(read)
        if args.dry_run:
            print(_dump(props), end="")
        else:
            (root / PROPERTIES).write_text(_dump(props))
            print(f"wrote {root / PROPERTIES}", file=sys.stderr)
    else:
        failures = roundtrip(root)
        for f in failures:
            print(f, file=sys.stderr)
        print("roundtrip OK" if not failures else f"{len(failures)} roundtrip failure(s)")
        return 1 if failures else 0
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
