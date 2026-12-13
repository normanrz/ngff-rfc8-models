# rfc8-model

Pydantic model of the OME-Zarr RFC-8 draft, for discussing the spec.

## WEBKNOSSOS roundtrip

`wk-roundtrip` converts a WEBKNOSSOS
[`datasource-properties.json`](https://github.com/scalableminds/webknossos-libs/blob/master/docs/src/webknossos-py/spec/datasource_properties.md)
to RFC-8 `zarr.json` metadata (a collection at the dataset root, one multiscale per layer) and back:

```sh
uv run wk-roundtrip wk2ome   path/to/dataset   # writes zarr.json files (merges into existing groups)
uv run wk-roundtrip ome2wk   path/to/dataset   # writes datasource-properties.json
uv run wk-roundtrip roundtrip path/to/dataset  # WK -> OME -> WK and OME -> WK -> OME, writes nothing
uv run wk-roundtrip schema                     # JSON schema of the extension
```

Examples are in [`examples/webknossos`](examples/webknossos).

Anything core RFC-8 cannot express uses the `https://omezarr.webknossos.org/v1` extension
(`src/rfc8_model/webknossos.py`, schema in `extensions/omezarr.webknossos.org/v1/schema.json`).
Following [ome/ngff-rfc8-revisions#86](https://github.com/ome/ngff-rfc8-revisions/pull/86), its custom
types are named `<extension id>#<local name>`, e.g. `https://omezarr.webknossos.org/v1#layer`, and the
major version is part of the id. All field names are snake_case, also in nested objects; the converter maps
them to and from the WEBKNOSSOS camelCase keys. Only `default_view_configuration` is copied verbatim, because
its keys include layer names:

| Local name | Kind | Holds |
|---|---|---|
| `dataset` | trait on the collection | legacy `id`; voxel size if there are no layers |
| `view_configuration` | trait on the collection or a multiscale | `default_view_configuration` |
| `bounding_box` | trait on a multiscale | the layer's bounding box as `inclusive_min`/`exclusive_max` over all mag-1 array dimensions, like the array `bounds` of [ZEP 12](https://github.com/zarr-developers/zeps/pull/72); only when it is smaller than the array |
| `segmentation` | trait on a multiscale | marks a segmentation layer (no fields; until the labels sub-RFC) |
| `value_range` | trait on a multiscale | `min` and/or `max`: no voxel is outside them; WEBKNOSSOS `largestSegmentId` becomes `max` |
| `mesh`, `agglomerate`, `connectome`, `segment_index`, `cumsum` | nodes in the collection | one per WEBKNOSSOS attachment: `name`, `data_format`, and `data`, a locator to the file |
| `derived_from` | trait on an attachment node | `source`: a locator to the layer the attachment belongs to |
| `thin_plate_spline` | coordinate transformation | WEBKNOSSOS thin plate spline, in physical units |
| `url` | locator step | absolute mag paths (`s3://…`, `https://…`), followed by a core `zarr` step |

Layer `coordinateTransformations` become a `scene` trait on the collection. That trait maps each
layer's physical coordinate system to a shared `dataset.physical` system, using `identity`, `affine`
or `sequence`. Only `zarr3` layers are converted; layers in other data formats (WKW, Zarr 2, N5,
Neuroglancer precomputed) are dropped with a warning. The roundtrip compares against a normalized
form of the input (see `normalize_wk`): legacy `scale` arrays, default mag paths and default
`axisOrder` are canonicalized, and non-`zarr3` layers are removed.

`elementClass`, `numChannels` and `additionalAxes` always come from the mag-1 array's `zarr.json`, so
every layer needs a readable mag 1 (local, or over `http(s)://`). A layer whose values differ from the
array, or that uses `channelIndex`, is rejected. `uint24` is read as three `uint8` channels. Segmentation `mappings` are dropped with a
warning.
