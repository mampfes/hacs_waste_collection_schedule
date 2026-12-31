# isort: skip_file
# Import order here is load-bearing and must not be reordered: CollectionGroup
# has to be exported before collection_aggregator (which does
# `from . import CollectionGroup`) is imported, or that import hits a circular
# import on the partially-initialised package. CollectionBase is a backwards
# compatibility alias for the Collection class.
from .collection import CollectionFactory as Collection  # noqa: F401
from .collection import Collection as CollectionBase  # noqa: F401
from .collection import CollectionGroup  # noqa: F401
from .collection_aggregator import CollectionAggregator  # noqa: F401
from .icons import Icons  # noqa: F401
from .source_shell import (  # noqa: F401
    Customize,
    SourceShell,
    default_ignore_duplicates,
    source_supports_show_original_label,
)

import sys as _sys

if __name__ == "waste_collection_schedule":
    _sys.modules.setdefault(
        "custom_components.waste_collection_schedule.waste_collection_schedule",
        _sys.modules[__name__],
    )
elif (
    __name__ == "custom_components.waste_collection_schedule.waste_collection_schedule"
):
    _sys.modules.setdefault("waste_collection_schedule", _sys.modules[__name__])
