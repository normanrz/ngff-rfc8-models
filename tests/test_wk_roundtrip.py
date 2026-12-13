import json
from pathlib import Path

import pytest

from rfc8_model.webknossos import EXT
from rfc8_model.wk_roundtrip import fs_reader, main, ome_to_wk, overlay, roundtrip, wk_to_ome


def array(root: Path, path: str, shape: list[int], dtype: str) -> None:
    p = root / path / "zarr.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(
        json.dumps(
            {"zarr_format": 3, "node_type": "array", "shape": shape, "data_type": dtype}
        )
    )


def dataset(root: Path, props: dict) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "datasource-properties.json").write_text(json.dumps(props))
    return root


@pytest.fixture
def full(tmp_path: Path) -> Path:
    root = tmp_path / "full"
    array(root, "color/1", [3, 1024, 1024, 512], "uint8")
    array(root, "color/2-2-1", [3, 512, 512, 512], "uint8")
    array(root, "segmentation/1", [1, 1024, 1024, 512], "uint64")
    array(root, "4d/1", [1, 7, 5, 167, 439], "int8")
    array(root, "4d/2", [1, 7, 3, 84, 220], "int8")
    array(root, "rgb/1", [3, 64, 64, 64], "uint8")
    return dataset(
        root,
        {
            "version": 1,
            "id": {"name": "full", "team": "scm"},
            "scale": {"factor": [11.24, 11.24, 28.0], "unit": "nanometer"},
            "defaultViewConfiguration": {"position": [128, 128, 128], "zoom": 1.5},
            "dataLayers": [
                {
                    "name": "color",
                    "category": "color",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 1024, "height": 1024, "depth": 512},
                    "elementClass": "uint8",
                    "dataFormat": "zarr3",
                    "numChannels": 3,
                    "mags": [
                        {"mag": [1, 1, 1], "path": "./color/1"},
                        {"mag": [2, 2, 1], "path": "./color/2-2-1"},
                    ],
                    "defaultViewConfiguration": {"color": [255, 0, 0], "alpha": 80},
                },
                {
                    "name": "segmentation",
                    "category": "segmentation",
                    # cropped: differs from the array shape -> stored in Layer trait
                    "boundingBox": {"topLeft": [10, 20, 30], "width": 1000, "height": 1000, "depth": 480},
                    "elementClass": "uint64",
                    "dataFormat": "zarr3",
                    "numChannels": 1,
                    "largestSegmentId": {"customJsonEncoding": "bigint", "value": "18446744073709551615"},
                    "mappings": [],
                    "attachments": {
                        "meshes": [{"name": "m", "path": "./segmentation/meshes/m.hdf5", "dataFormat": "hdf5"}],
                        "segmentIndex": {"name": "si", "path": "./segmentation/si", "dataFormat": "zarr3"},
                    },
                    "mags": [{"mag": [1, 1, 1], "path": "./segmentation/1"}],
                    "coordinateTransformations": [
                        {
                            "type": "affine",
                            "matrix": [[1, 0, 0, 10], [0, 0.5, 0, 20], [0, 0, 1, 30], [0, 0, 0, 1]],
                        },
                        {
                            "type": "thin_plate_spline",
                            "correspondences": {
                                "source": [[0, 0, 0], [1, 2, 3]],
                                "target": [[1, 1, 1], [4, 5, 6]],
                            },
                        },
                    ],
                },
                {
                    "name": "4d",
                    "category": "color",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 439, "height": 167, "depth": 5},
                    "elementClass": "int8",
                    "dataFormat": "zarr3",
                    "numChannels": 1,
                    "mags": [
                        {"mag": [1, 1, 1], "axisOrder": {"c": 0, "x": 4, "y": 3, "z": 2}},
                        {"mag": [2, 2, 2], "axisOrder": {"c": 0, "x": 4, "y": 3, "z": 2}},
                    ],
                    "additionalAxes": [{"name": "t", "bounds": [0, 7], "index": 1}],
                    "coordinateTransformations": [
                        {"type": "affine", "matrix": [[0, -1, 0, 5], [1, 0, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]]}
                    ],
                },
                {
                    # packed RGB: three uint8 channels
                    "name": "rgb",
                    "category": "color",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 64, "height": 64, "depth": 64},
                    "elementClass": "uint24",
                    "dataFormat": "zarr3",
                    "mags": [{"mag": [1, 1, 1], "path": "./rgb/1"}],
                },
            ],
        },
    )


@pytest.fixture
def legacy(tmp_path: Path) -> Path:
    root = tmp_path / "legacy"
    array(root, "color/1", [1, 1024, 1024, 512], "uint8")
    array(root, "../other_dataset/seg/1", [1, 10, 10, 10], "uint32")
    return dataset(
        root,
        {
            "id": {"name": "legacy", "team": ""},
            "scale": [11.24, 11.24, 28.0],
            "dataLayers": [
                {
                    "name": "color",
                    "category": "color",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 1024, "height": 1024, "depth": 512},
                    "elementClass": "uint8",
                    "dataFormat": "zarr3",
                    "mags": [{"mag": [1, 1, 1]}, {"mag": [2, 2, 2]}],
                },
                {
                    "name": "seg",
                    "category": "segmentation",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 10, "height": 10, "depth": 10},
                    "elementClass": "uint32",
                    "dataFormat": "zarr3",
                    "largestSegmentId": 17,
                    "mags": [{"mag": [1, 1, 1], "path": "../other_dataset/seg/1"}],
                },
                {
                    # not zarr3: dropped
                    "name": "wkw",
                    "category": "color",
                    "boundingBox": {"topLeft": [0, 0, 0], "width": 10, "height": 10, "depth": 10},
                    "elementClass": "uint8",
                    "dataFormat": "wkw",
                    "wkwResolutions": [{"resolution": [1, 1, 1], "cubeLength": 1024}],
                },
            ],
        },
    )


def test_roundtrip_full(full: Path) -> None:
    assert roundtrip(full) == []


@pytest.mark.filterwarnings("ignore:layer wkw")
def test_roundtrip_legacy(legacy: Path) -> None:
    assert roundtrip(legacy) == []


def test_non_zarr3_layers_are_dropped(legacy: Path) -> None:
    props = json.loads((legacy / "datasource-properties.json").read_text())
    with pytest.warns(UserWarning, match="layer wkw: dropping dataFormat 'wkw'"):
        docs = wk_to_ome(props, fs_reader(legacy))
    assert "wkw/zarr.json" not in docs
    nodes = docs["zarr.json"]["attributes"]["ome"]["content"]["nodes"]
    assert [n["name"] for n in nodes] == ["color", "seg"]


def _props(root: Path) -> dict:
    return json.loads((root / "datasource-properties.json").read_text())


def _layer(root: Path, name: str) -> dict:
    return next(layer for layer in _props(root)["dataLayers"] if layer["name"] == name)


def test_bounding_box_only_stored_when_cropped(full: Path) -> None:
    docs = wk_to_ome(_props(full), fs_reader(full))
    color = docs["color/zarr.json"]["attributes"]["ome"]["content"]
    assert f"{EXT}#bounding_box" not in {tr["type"] for tr in color.get("traits", [])}
    seg = docs["segmentation/zarr.json"]["attributes"]["ome"]["content"]
    (bbox,) = [tr for tr in seg["traits"] if tr["type"] == f"{EXT}#bounding_box"]
    assert bbox == {
        "type": f"{EXT}#bounding_box",
        # c, x, y, z
        "inclusive_min": [0, 10, 20, 30],
        "exclusive_max": [1, 1010, 1020, 510],
    }


def test_uint24_becomes_three_uint8_channels(full: Path) -> None:
    layer = _layer_after_roundtrip(full, "rgb")
    assert (layer["elementClass"], layer["numChannels"]) == ("uint8", 3)


def _layer_after_roundtrip(root: Path, name: str) -> dict:
    read = fs_reader(root)
    props = ome_to_wk(overlay(read, wk_to_ome(_props(root), read)))
    return next(layer for layer in props["dataLayers"] if layer["name"] == name)


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"elementClass": "uint16"}, "elementClass 'uint16' differs from the array"),
        ({"numChannels": 2}, "numChannels 2 differs from the array"),
        (
            {"mags": [{"mag": [1, 1, 1], "path": "./color/1", "channelIndex": 1}]},
            "channelIndex cannot be represented",
        ),
        ({"mags": [{"mag": [2, 2, 1], "path": "./color/2-2-1"}]}, "no mag 1"),
        ({"mags": [{"mag": [1, 1, 1], "path": "s3://bucket/color/1"}]}, "cannot read array metadata"),
    ],
)
def test_unrepresentable_layers_fail(full: Path, change: dict, message: str) -> None:
    props = _props(full)
    props["dataLayers"][0].update(change)
    with pytest.raises(ValueError, match=message):
        wk_to_ome(props, fs_reader(full))


def test_remote_array_metadata_is_read(full: Path) -> None:
    url = "https://example.org/ds/color/1"
    local = fs_reader(full)
    remote = {f"{url}/zarr.json": local("color/1/zarr.json")}

    def read(rel: str):
        return remote[rel] if rel in remote else local(rel)

    props = _props(full)
    props["dataLayers"][0]["mags"] = [{"mag": [1, 1, 1], "path": url}]
    docs = wk_to_ome(props, read)
    (arr,) = docs["color/zarr.json"]["attributes"]["ome"]["content"]["data"]
    assert arr["ref"] == {"steps": [{"type": f"{EXT}#url", "url": url}, {"type": "zarr"}]}


def test_cli_writes_files(full: Path) -> None:
    original = json.loads((full / "datasource-properties.json").read_text())
    assert main(["wk2ome", str(full)]) == 0
    (full / "datasource-properties.json").unlink()
    assert main(["ome2wk", str(full)]) == 0
    restored = json.loads((full / "datasource-properties.json").read_text())
    assert restored["dataLayers"][0] == original["dataLayers"][0]
    assert ome_to_wk(fs_reader(full)) == restored


def test_roundtrip_reports_dropped_fields(full: Path) -> None:
    props = json.loads((full / "datasource-properties.json").read_text())
    props["dataLayers"][0]["unknownField"] = 1
    (full / "datasource-properties.json").write_text(json.dumps(props))
    (failure,) = roundtrip(full)
    assert '-      "unknownField": 1' in failure


EXAMPLES = Path(__file__).parent.parent / "examples" / "webknossos"


@pytest.mark.parametrize("name", sorted(p.name for p in EXAMPLES.iterdir() if p.is_dir()))
def test_examples_are_up_to_date(name: str) -> None:
    root = EXAMPLES / name
    read = fs_reader(root)
    for rel, doc in wk_to_ome(json.loads((root / "datasource-properties.json").read_text()), read).items():
        assert read(rel) == doc, f"{name}/{rel} is stale; run `uv run wk-roundtrip wk2ome {root}`"
    assert roundtrip(root) == []


def test_bounding_box_on_non_spatial_axis_fails(full: Path) -> None:
    assert main(["wk2ome", str(full)]) == 0
    path = full / "segmentation" / "zarr.json"
    doc = json.loads(path.read_text())
    (bbox,) = [tr for tr in doc["attributes"]["ome"]["content"]["traits"] if tr["type"] == f"{EXT}#bounding_box"]
    bbox["inclusive_min"][0] = 1  # the channel axis
    path.write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="can only restrict x, y and z, not c"):
        ome_to_wk(fs_reader(full))


def test_segmentation_traits_and_attachment_nodes(full: Path) -> None:
    docs = wk_to_ome(_props(full), fs_reader(full))
    seg = docs["segmentation/zarr.json"]["attributes"]["ome"]["content"]
    traits = {tr["type"]: tr for tr in seg["traits"]}
    assert traits[f"{EXT}#segmentation"] == {"type": f"{EXT}#segmentation"}
    # uint64 max, a plain integer rather than WEBKNOSSOS' bigint string
    assert traits[f"{EXT}#value_range"] == {"type": f"{EXT}#value_range", "max": 2**64 - 1}
    nodes = docs["zarr.json"]["attributes"]["ome"]["content"]["nodes"]
    (mesh,) = [n for n in nodes if n["type"] == f"{EXT}#mesh"]
    assert mesh["traits"] == [
        {"type": f"{EXT}#derived_from", "source": {"steps": [{"type": "id", "id": "segmentation"}]}}
    ]
    assert mesh["data"] == {"steps": [{"type": "relative", "path": "./segmentation/meshes/m.hdf5"}]}


def test_mappings_are_dropped(full: Path) -> None:
    props = _props(full)
    props["dataLayers"][1]["mappings"] = ["m1"]
    with pytest.warns(UserWarning, match="layer segmentation: dropping mappings"):
        wk_to_ome(props, fs_reader(full))


def test_unknown_attachment_kind_fails(full: Path) -> None:
    props = _props(full)
    props["dataLayers"][1]["attachments"]["skeletons"] = []
    with pytest.raises(ValueError, match="unknown attachment kind 'skeletons'"):
        wk_to_ome(props, fs_reader(full))


def test_value_range_needs_a_bound() -> None:
    from rfc8_model.webknossos import validate

    with pytest.raises(ValueError, match="needs `min`, `max` or both"):
        validate({"type": f"{EXT}#value_range"})
    with pytest.raises(ValueError, match="must not exceed"):
        validate({"type": f"{EXT}#value_range", "min": 2, "max": 1})
    assert validate({"type": f"{EXT}#value_range", "min": -0.5, "max": 1.5})["min"] == -0.5
