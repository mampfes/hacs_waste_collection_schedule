"""Fingerprints for persistent schedules, independent of exact-rule order."""

import hashlib
import json
from copy import deepcopy
from itertools import permutations
from typing import Any

from .source_shell import _is_glob

# Old caches stored only a digest, not the original order. Bound the effort
# spent recovering equivalent legacy keys (at most 6! = 720 candidates).
MAX_LEGACY_RULES = 6


class ScheduleCacheKey:
    """Snapshot the schedule-shaping configuration at coordinator creation."""

    def __init__(
        self, source: dict[str, Any], options: dict[str, Any], customize: dict[str, Any]
    ):
        self._source, self._options, self._rules = deepcopy(
            (source, options, list(customize.items()))
        )
        # Exact keys always win over globs, irrespective of insertion order.
        # Globs are tested in definition order, so preserve their relative order.
        exact = sorted(rule for rule in self._rules if not _is_glob(rule[0]))
        self._globs = [rule for rule in self._rules if _is_glob(rule[0])]
        self.digest = self._hash(exact + self._globs)

    def _hash(self, rules):
        shaping = [self._source, self._options, list(rules)]
        dump = json.dumps(shaping, sort_keys=True, default=str)
        return hashlib.sha256(dump.encode()).hexdigest()

    def matches(self, stored: object) -> bool:
        """Accept current and provably equivalent legacy fingerprints only."""
        if not isinstance(stored, str):
            return False
        if stored in (self.digest, self._hash(self._rules)):
            return True
        if len(self._rules) > MAX_LEGACY_RULES:
            return False
        # HA may have reordered exact keys on disk. Try legacy orderings, but
        # never accept one that changes wildcard priority, values or address.
        # A successful live fetch writes the canonical digest as usual.
        return any(
            self._hash(order) == stored
            for order in permutations(self._rules)
            if [rule for rule in order if _is_glob(rule[0])] == self._globs
        )
