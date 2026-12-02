from uuid import uuid7

from rfc8_model.aux import StandaloneJson, ZarrJson
from rfc8_model.models import (
    AffineCoordinateTransformation,
    CollectionNode,
    CoordinateSystem,
    IdLocatorStep,
    Locator,
    MultiscaleNode,
    MultiscaleNodeArray,
    MultiscaleNodeReference,
    RelativeLocatorStep,
    ScaleDownsamplingCoordinateTransformation,
    SceneTrait,
    SpaceCoordinateSystemAxis,
    ZarrLocatorStep,
)

multiscale_zarr_group = ZarrJson.with_ome(
    MultiscaleNode(
        coordinate_systems=(),
        arrays=(
            MultiscaleNodeArray(
                ref=Locator(steps=(ZarrLocatorStep(path="s0"),)),
                downsamplingTransformations=(
                    ScaleDownsamplingCoordinateTransformation(
                        scale=(1.0, 1.0, 1.0, 1.0)
                    ),
                )
            ),
            MultiscaleNodeArray(
                ref=Locator(steps=(ZarrLocatorStep(path="s1"),)),
                downsamplingTransformations=(
                    ScaleDownsamplingCoordinateTransformation(
                        scale=(1.0, 2.0, 2.0, 2.0)
                    ),
                )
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
                id="000002",
                name="physical",
                axes=[SpaceCoordinateSystemAxis(type="space")] * 3,
            ),
        ),
        arrays=(
            MultiscaleNodeArray(
                ref=Locator(steps=(ZarrLocatorStep(path="s0"),)),
                downsamplingTransformations=(
                    ScaleDownsamplingCoordinateTransformation(scale=(1.0, 1.0, 1.0)),
                )
            ),
        ),
    ),
    traits=(
        SceneTrait(
            coordinate_systems=(
                CoordinateSystem(
                    id="000004",
                    name="atlas",
                    axes=[SpaceCoordinateSystemAxis(type="space")] * 3,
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
                    input=Locator(
                        steps=(IdLocatorStep(id="000002"),)
                    ),
                    # coordinate system "atlas" of the document trait
                    output=Locator(
                        steps=(IdLocatorStep(id="000004"),)
                    ),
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

print(repr(multiscale_zarr_group))
print(repr(collection_standalone_file))
print(repr(collection_zarr_group))
print(repr(brain_zarr_group))
print(repr(brain_collection_zarr_group))

# Round-trip through JSON to check that the examples validate.
for doc in (
    multiscale_zarr_group,
    collection_standalone_file,
    collection_zarr_group,
    brain_zarr_group,
    brain_collection_zarr_group,
):
    assert type(doc).model_validate_json(doc.model_dump_json()) == doc

# Locator rules: an `id` step may only come last, and array locators have none.
for bad in (
    lambda: Locator(steps=()),
    lambda: Locator(steps=(IdLocatorStep(id="a"), ZarrLocatorStep(path="b"))),
    lambda: MultiscaleNodeArray(
        ref=Locator(steps=(IdLocatorStep(id="a"),)),
        downsamplingTransformations=(
            ScaleDownsamplingCoordinateTransformation(scale=(1.0,)),
        ),
    ),
    lambda: ZarrLocatorStep(path="../raw"),
):
    try:
        bad()
    except ValueError:
        pass
    else:
        raise AssertionError("expected a validation error")
