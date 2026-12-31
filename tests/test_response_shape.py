import os
import sys
import typing

import pytest

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule.response_shape import (  # isort:skip
    ResponseShapeError,
    validate,
)


class Pep604Item(typing.TypedDict):
    name: str
    color: str | None


class OptionalItem(typing.TypedDict):
    name: str
    color: typing.Optional[str]  # noqa: UP045


@pytest.mark.parametrize("shape", [Pep604Item, OptionalItem])
def test_union_field_of_wrong_type_is_rejected(shape: type) -> None:
    """A ``str | None`` field used to be skipped, so a provider sending a
    number there passed validation silently. ``Optional[str]`` was checked."""
    with pytest.raises(ResponseShapeError, match=r"\$\.color"):
        validate({"name": "bin", "color": 1}, shape)


@pytest.mark.parametrize("shape", [Pep604Item, OptionalItem])
def test_union_field_accepts_its_members(shape: type) -> None:
    assert validate({"name": "bin", "color": "green"}, shape) == {
        "name": "bin",
        "color": "green",
    }
    assert validate({"name": "bin", "color": None}, shape) == {
        "name": "bin",
        "color": None,
    }


def test_union_inside_a_list_is_rejected() -> None:
    with pytest.raises(ResponseShapeError, match=r"\$\[1\]\.color"):
        validate(
            [{"name": "a", "color": None}, {"name": "b", "color": 2}], list[Pep604Item]
        )
