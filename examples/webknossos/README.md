# WEBKNOSSOS examples

Datasets converted with `wk-roundtrip`. Each one has:

- `datasource-properties.json`: the WEBKNOSSOS input
- `<layer>/<mag>/zarr.json`: Zarr 3 array metadata only, no chunks. The converter reads it to work out which layer values it doesn't need to store.
- `zarr.json` and `<layer>/zarr.json`: the RFC-8 output, generated with `uv run wk-roundtrip wk2ome examples/webknossos/<name>`

| Example | Shows |
|---|---|
| `simple` | A color and a segmentation layer. Every layer value comes from the arrays, so no `Layer` trait is written. |
| `full` | View configurations, a cropped bounding box, segmentation attachments, affine and thin plate spline transforms, a 4D layer with `t` and a custom axis order, a `channelIndex` into a shared array, and a remote `s3://` mag |

`tests/test_wk_roundtrip.py` checks that the outputs are up to date and round-trip.
