from uuid import uuid7

from rfc8_model.aux import StandaloneJson, ZarrJson
from rfc8_model.models import (
    AffineCoordinateTransformation,
    CollectionNode,
    CoordinateSystem,
    CoordinateTransformationReference,
    IdReferenceLocator,
    MultiscaleNode,
    MultiscaleNodeArray,
    MultiscaleNodeReference,
    RelativePathReferenceLocator,
    ScaleDownsamplingCoordinateTransformation,
    SceneTrait,
    SpaceCoordinateSystemAxis,
    ZarrReferenceLocator,
)

multiscale_zarr_group = ZarrJson.with_ome(
    MultiscaleNode(
        coordinate_systems=(),
        arrays=(
            MultiscaleNodeArray(
                downsamplingTransformations=(
                    ScaleDownsamplingCoordinateTransformation(
                        scale=(1.0, 1.0, 1.0, 1.0)
                    ),
                )
            ),
            MultiscaleNodeArray(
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
                ref=(
                    RelativePathReferenceLocator(path="./raw"),
                    ZarrReferenceLocator(),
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
                ref=(ZarrReferenceLocator(path="./raw"),),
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
                    input=CoordinateTransformationReference(
                        ref=(IdReferenceLocator(id="000002"),)
                    ),
                    # coordinate system "atlas" of the document trait
                    output=CoordinateTransformationReference(
                        ref=(IdReferenceLocator(id="000004"),)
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
                ref=(ZarrReferenceLocator(path="./brain"),),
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
                        input=CoordinateTransformationReference(
                            ref=(
                                ZarrReferenceLocator(path="./brain"),
                                IdReferenceLocator(id="000004"),
                            )
                        ),
                        output=CoordinateTransformationReference(
                            ref=(
                                ZarrReferenceLocator(path="./brain"),
                                IdReferenceLocator(id="000002"),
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

# Round-trip through JSON to check that document traits validate.
for doc in (brain_zarr_group, brain_collection_zarr_group):
    assert type(doc).model_validate_json(doc.model_dump_json()) == doc
