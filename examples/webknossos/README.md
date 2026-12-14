# WEBKNOSSOS examples

Datasets converted with `wk-roundtrip`. Each one has:

- `datasource-properties.json`: the WEBKNOSSOS input
- `<layer>/<mag>/zarr.json`: Zarr 3 array metadata only, no chunks. The converter reads the element class, channel count and additional axes from it.
- `zarr.json` and `<layer>/zarr.json`: the RFC-8 output, generated with `uv run wk-roundtrip wk2ome examples/webknossos/<name>`

| Example | Shows |
|---|---|
| `simple` | A color and a segmentation layer whose bounding boxes match the arrays, so no `bounding_box` trait is written |
| `full` | View configurations, a cropped bounding box, segmentation attachments, affine and thin plate spline transforms, a 4D layer with `t` and a custom axis order, and a `uint24` (RGB) layer stored as three `uint8` channels |
| `l4dense_motta_et_al_demo` | A real dataset ([source](https://static.webknossos.org/data/l4dense_motta_et_al_demo/datasource-properties.json)), with array metadata copied from the published arrays. Cropped `color` and `segmentation` layers, a `uint24` `predictions` layer, and 23 segmentation attachments (a mesh, 20 agglomerates, a segment index and a connectome) |

`tests/test_wk_roundtrip.py` checks that the outputs are up to date and round-trip.
