import datetime
import os
import sys

import pytest

sys.path.append(
    os.path.join(
        os.path.dirname(__file__), "../custom_components/waste_collection_schedule"
    )
)

from waste_collection_schedule import recurrence  # isort:skip


def test_recurring_from_anchor_advances_the_anchor_to_after() -> None:
    dates = recurrence.recurring_from_anchor(
        datetime.date(2026, 1, 1),
        datetime.timedelta(days=14),
        3,
        after=datetime.date(2026, 12, 30),
    )

    assert dates == [
        datetime.date(2026, 12, 31),
        datetime.date(2027, 1, 14),
        datetime.date(2027, 1, 28),
    ]


def test_recurring_from_anchor_keeps_an_anchor_already_past_after() -> None:
    dates = recurrence.recurring_from_anchor(
        datetime.date(2026, 6, 1),
        datetime.timedelta(weeks=1),
        2,
        after=datetime.date(2026, 1, 1),
    )

    assert dates == [datetime.date(2026, 6, 1), datetime.date(2026, 6, 8)]


@pytest.mark.parametrize(
    "step",
    [datetime.timedelta(0), datetime.timedelta(days=-14)],
    ids=["zero", "negative"],
)
def test_recurring_from_anchor_rejects_a_step_that_never_advances(
    step: datetime.timedelta,
) -> None:
    """A zero step used to loop forever and a negative one raised
    OverflowError after walking the date range backwards."""
    with pytest.raises(ValueError, match="step must be positive"):
        recurrence.recurring_from_anchor(
            datetime.date(2026, 1, 1),
            step,
            3,
            after=datetime.date(2026, 6, 1),
        )
