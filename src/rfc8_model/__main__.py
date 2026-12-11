import json
from pathlib import Path
from uuid import uuid7

from pydantic import MISSING

from rfc8_model.aux import OmeAttributes, StandaloneJson, ZarrJson
from rfc8_model.extensions import Extension
from rfc8_model.models import (
    AffineCoordinateTransformation,
    CollectionNode,
    CollectionNodeReference,
    CoordinateSystem,
    CustomTrait,
    IdLocatorStep,
    JsonLocatorStep,
    Locator,
    MultiscaleNode,
    MultiscaleNodeArray,
    MultiscaleNodeReference,
    RelativeLocatorStep,
    ScaleCoordinateTransformation,
    ScaleDownsamplingCoordinateTransformation,
    SceneTrait,
    SpaceCoordinateSystemAxis,
    ZarrLocatorStep,
)

# Extension used by the custom trait in the `experiment` example.
EXTENSION = {
    "id": "https://viewer-a.example.com/settings/",
    "version": "1.0",
    "name": "Viewer A settings",
    "important": False,
    "schemas": [
        {
            "type": "jsonschema",
            "url": "https://viewer-a.example.com/settings/1.0/schema.json",
        }
    ],
}

multiscale_zarr_group = ZarrJson.with_ome(
    MultiscaleNode(
        id=str(uuid7()),
        coordinate_systems=(),
        coordinate_transformations=(),
        data=(
            # the highest-resolution array needs no downsampling transformations
            MultiscaleNodeArray(ref=Locator(steps=(ZarrLocatorStep(path="s0"),))),
            MultiscaleNodeArray(
                ref=Locator(steps=(ZarrLocatorStep(path="s1"),)),
                downsampling_transformations=(
                    ScaleDownsamplingCoordinateTransformation(
                        type="scale", scale=(1.0, 2.0, 2.0, 2.0)
                    ),
                ),
            ),
        ),
    )
)


collection_standalone_file = StandaloneJson.with_ome(
    CollectionNode(
        id=str(uuid7()),
        nodes=(
            MultiscaleNodeReference(
                id=str(uuid7()),
                ref=Locator(
                    steps=(
                        RelativeLocatorStep(path="./raw"),
                        ZarrLocatorStep(),
                    )
                ),
            ),
        ),
    )
)

collection_zarr_group = ZarrJson.with_ome(
    CollectionNode(
        id=str(uuid7()),
        nodes=(
            MultiscaleNodeReference(
                id=str(uuid7()),
                ref=Locator(steps=(ZarrLocatorStep(path="./raw"),)),
            ),
        ),
    )
)

# Document trait: the "atlas" coordinate system and the affine from the
# multiscale's "physical" coordinate system to it belong to the metadata
# document, not to the multiscale node definition.
brain_zarr_group = ZarrJson.with_ome(
    MultiscaleNode(
        id="000001",
        name="brain",
        coordinate_systems=(
            CoordinateSystem(
                type="coordinate_system",
                id="000002",
                name="physical",
                axes=[
                    SpaceCoordinateSystemAxis(type="space", name=n, unit="micrometer")
                    for n in "zyx"
                ],
            ),
        ),
        data=(
            MultiscaleNodeArray(
                ref=Locator(steps=(ZarrLocatorStep(path="s0"),)),
                downsampling_transformations=(
                    ScaleDownsamplingCoordinateTransformation(
                        type="scale", scale=(1.0, 1.0, 1.0)
                    ),
                ),
            ),
        ),
        coordinate_transformations=(
            # from the multiscale itself to its "physical" coordinate system
            ScaleCoordinateTransformation(
                scale=(0.5, 0.5, 0.5),
                input=Locator(steps=(IdLocatorStep(id="000001"),)),
                output=Locator(steps=(IdLocatorStep(id="000002"),)),
            ),
        ),
    ),
    traits=(
        SceneTrait(
            coordinate_systems=(
                CoordinateSystem(
                    type="coordinate_system",
                    id="000004",
                    name="atlas",
                    axes=[
                        SpaceCoordinateSystemAxis(
                            type="space", name=n, unit="micrometer"
                        )
                        for n in "zyx"
                    ],
                ),
            ),
            coordinate_transformations=(
                AffineCoordinateTransformation(
                    affine=(
                        (1.0, 0.0, 0.0, 0.0),
                        (0.0, 1.0, 0.0, 0.0),
                        (0.0, 0.0, 1.0, 0.0),
                    ),
                    # coordinate system "physical" of the multiscale
                    input=Locator(steps=(IdLocatorStep(id="000002"),)),
                    # coordinate system "atlas" of the document trait
                    output=Locator(steps=(IdLocatorStep(id="000004"),)),
                ),
            ),
        ),
    ),
)

# A collection referencing "brain" does not see the scene trait as a trait of
# the multiscale, but it can locate the "atlas" coordinate system by ID.
brain_collection_zarr_group = ZarrJson.with_ome(
    CollectionNode(
        id=str(uuid7()),
        nodes=(
            MultiscaleNodeReference(
                id="000001",
                ref=Locator(steps=(ZarrLocatorStep(path="./brain"),)),
            ),
        ),
        traits=(
            SceneTrait(
                coordinate_transformations=(
                    AffineCoordinateTransformation(
                        affine=(
                            (1.0, 0.0, 0.0, 0.0),
                            (0.0, 1.0, 0.0, 0.0),
                            (0.0, 0.0, 1.0, 0.0),
                        ),
                        input=Locator(
                            steps=(
                                ZarrLocatorStep(path="./brain"),
                                IdLocatorStep(id="000004"),
                            )
                        ),
                        output=Locator(
                            steps=(
                                ZarrLocatorStep(path="./brain"),
                                IdLocatorStep(id="000002"),
                            )
                        ),
                    ),
                ),
            ),
        ),
    )
)

# A collection's `nodes` may mix node definitions (no `ref`) and node
# references (with `ref`) of any node type. The inlined multiscale's locators
# resolve relative to the collection's document.
experiment_zarr_group = ZarrJson.with_ome(
    CollectionNode(
        id="000001",
        name="experiment",
        nodes=(
            # nested collection definition
            CollectionNode(
                id="000002",
                name="plate1",
                nodes=(
                    # inlined multiscale definition
                    MultiscaleNode(
                        id="000003",
                        name="A1",
                        coordinate_systems=(
                            CoordinateSystem(
                                type="coordinate_system",
                                id="000004",
                                name="physical",
                                axes=[
                                    SpaceCoordinateSystemAxis(type="space", name=n)
                                    for n in "yx"
                                ],
                            ),
                        ),
                        coordinate_transformations=(
                            ScaleCoordinateTransformation(
                                scale=(0.5, 0.5),
                                input=Locator(steps=(IdLocatorStep(id="000003"),)),
                                output=Locator(steps=(IdLocatorStep(id="000004"),)),
                            ),
                        ),
                        data=(
                            MultiscaleNodeArray(
                                ref=Locator(steps=(ZarrLocatorStep(path="A1/s0"),)),
                                downsampling_transformations=(
                                    ScaleDownsamplingCoordinateTransformation(
                                        type="scale", scale=(1.0, 1.0)
                                    ),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
            # collection stored in another document
            CollectionNodeReference(
                id="000005",
                name="plate2",
                ref=Locator(
                    steps=(
                        RelativeLocatorStep(path="../plate2.json"),
                        JsonLocatorStep(),
                    )
                ),
            ),
            # multiscale stored in another document; its `name` and traits
            # apply in the context of this collection only
            MultiscaleNodeReference(
                id="000006",
                name="nuclei (experiment view)",
                ref=Locator(steps=(ZarrLocatorStep(path="./nuclei"),)),
                traits=(
                    CustomTrait(
                        type="https://viewer-a.example.com/settings/Layer",
                        contrast_limits=[110, 3800],
                    ),
                ),
            ),
        ),
    ),
    extension_manifest=(Extension.model_validate(EXTENSION),),
)

print(repr(multiscale_zarr_group))
print(repr(collection_standalone_file))
print(repr(collection_zarr_group))
print(repr(brain_zarr_group))
print(repr(brain_collection_zarr_group))
print(repr(experiment_zarr_group))

# Round-trip through JSON to check that the examples validate.
for doc in (
    multiscale_zarr_group,
    collection_standalone_file,
    collection_zarr_group,
    brain_zarr_group,
    brain_collection_zarr_group,
    experiment_zarr_group,
):
    assert type(doc).model_validate_json(doc.model_dump_json()) == doc

# Locator rules: steps must accept the previous step's result, and array
# locators must locate a Zarr array.
for bad in (
    lambda: Locator(steps=()),
    lambda: Locator(steps=(IdLocatorStep(id="a"), ZarrLocatorStep(path="b"))),
    lambda: MultiscaleNodeArray(ref=Locator(steps=(IdLocatorStep(id="a"),))),
    lambda: ZarrLocatorStep(path="../raw"),
    # a node reference must not carry the body fields of its node type
    lambda: MultiscaleNodeReference.model_validate(
        {
            "id": "a",
            "ref": {"steps": [{"type": "zarr", "path": "./raw"}]},
            "data": [],
        }
    ),
    # all but the highest-resolution array need downsampling transformations
    lambda: MultiscaleNode(
        id="a",
        coordinate_systems=(),
        coordinate_transformations=(),
        data=(MultiscaleNodeArray(), MultiscaleNodeArray()),
    ),
    # extension ids are unique within the manifest, and schemas are required
    lambda: OmeAttributes.model_validate(
        {
            "version": "0.x",
            "extension_manifest": [EXTENSION, EXTENSION],
            "content": multiscale_zarr_group.attributes.ome.content,
        }
    ),
    lambda: Extension.model_validate({"id": "https://x.example/", "version": "1"}),
    lambda: Extension.model_validate({"id": "", "version": "1", "schemas": []}),
    # steps must accept the previous step's result
    lambda: Locator.model_validate(
        {"steps": [{"type": "zarr", "path": "a"}, {"type": "json"}]}
    ),
    lambda: Locator.model_validate({"steps": [{"type": "json"}]}),
    lambda: Locator.model_validate(
        {"steps": [{"type": "relative", "path": "../a"}, {"type": "id", "id": "b"}]}
    ),
    # array locators locate a Zarr array, node references a node
    lambda: MultiscaleNodeArray(
        ref=Locator(steps=(RelativeLocatorStep(path="../a.json"), JsonLocatorStep()))
    ),
    lambda: MultiscaleNodeReference(
        id="a", ref=Locator(steps=(RelativeLocatorStep(path="../a"),))
    ),
    # an explicit MISSING path is fine, `..` is not
    lambda: ZarrLocatorStep(path="a/../b"),
    # node definitions must not have `ref`, also custom ones
    lambda: OmeAttributes.model_validate(
        {
            "version": "0.x",
            "content": {
                "type": "https://x.example/Table",
                "id": "a",
                "ref": {"steps": [{"type": "zarr", "path": "./t"}]},
            },
        }
    ),
    lambda: MultiscaleNode.model_validate(
        {
            "id": "a",
            "ref": {"steps": [{"type": "zarr", "path": "./a"}]},
            "data": [],
            "coordinate_systems": [],
            "coordinate_transformations": [],
        }
    ),
    # downsampling transformations: `type` required, no other fields
    lambda: MultiscaleNodeArray.model_validate(
        {"downsampling_transformations": [{"scale": [1.0, 2.0]}]}
    ),
    lambda: MultiscaleNodeArray.model_validate(
        {
            "downsampling_transformations": [
                {
                    "type": "scale",
                    "scale": [1.0, 2.0],
                    "input": {"steps": [{"type": "id", "id": "a"}]},
                }
            ]
        }
    ),
    # required fields without defaults
    lambda: CoordinateSystem.model_validate({"id": "a", "axes": []}),
    lambda: OmeAttributes.model_validate(
        {"content": multiscale_zarr_group.attributes.ome.content}
    ),
    # a non-string `type` is a validation error, not a crash
    lambda: Locator.model_validate({"steps": [{"type": []}]}),
):
    try:
        bad()
    except ValueError:
        pass
    else:
        raise AssertionError("expected a validation error")

# Allowed: same-document node references, custom steps after an `id` step
# (a custom step type may accept a declaration), `index` axes, and extension
# fields on custom axes.
ZarrLocatorStep(path=MISSING)
assert CoordinateSystem.model_validate(
    {
        "type": "coordinate_system",
        "id": "a",
        "axes": [
            {"type": "index", "name": "i"},
            {"type": "https://x.example/Axis", "name": "c", "extra": 1},
        ],
    }
).model_dump()["axes"] == [
    {"type": "index", "name": "i"},
    {"type": "https://x.example/Axis", "name": "c", "extra": 1},
]
MultiscaleNodeReference(id="a", ref=Locator(steps=(IdLocatorStep(id="b"),)))
Locator.model_validate(
    {
        "steps": [
            {"type": "id", "id": "a"},
            {"type": "https://ngff.example.org/jsonpath/", "expr": "$.name"},
        ]
    }
)

# The examples in ome/ngff-rfc8-revisions validate and round-trip unchanged.
upstream_examples = Path(__file__).parents[2] / "examples" / "upstream"
for path in sorted(upstream_examples.glob("*.json")):
    raw = json.loads(path.read_text())
    doc = StandaloneJson.model_validate(raw)
    assert json.loads(doc.model_dump_json()) == raw, path.name
    print(f"validated {path.name}")
