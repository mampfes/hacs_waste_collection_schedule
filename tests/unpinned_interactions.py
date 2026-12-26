"""The ratchet of ``test_the_unpinned_interaction_count_only_goes_down``.

Every recorded interaction with no stored body is a request that cannot be
pinned, whatever happens at replay time. It is a static property of the
committed fixtures, so it is exactly reproducible, and re-recording a source is
the only thing that moves it. Lower it every time you re-record: that is how the
debt gets paid off (#7102).

It has a file of its own so that lowering it does not count as a change to the
replay, which would replay every cassette (see ``tools/affected_sources.py``).
"""

UNPINNED_INTERACTIONS = 980
