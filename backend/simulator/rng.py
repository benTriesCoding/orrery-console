"""Reproducible random numbers and IDs (FR-SIM-01: deterministic for a given SIM_SEED).

RandomStreams gives each part of the simulator its own random-number generator,
derived from the seed and a name ("demand", "movement", ...). Separate streams mean
that an extra random draw in one part (say, party sizes) does not shift the numbers
another part receives (say, vehicle speeds), so changes stay local and runs with the
same seed stay identical.

IdFactory makes unique, reproducible IDs: the same seed and run name always give
the same IDs in the same order. The engine's run name is the region and the run's
start time, so a restarted simulation never reuses an ID that is already stored, and
two regions started at the same moment never give the same ID (D-178).

Python's built-in hash() is randomized per process, so names are turned into seeds
with SHA-256 instead.
"""

import hashlib
import random
import uuid

# A fixed namespace for uuid5. Any constant UUID works; this one was generated once.
_ID_NAMESPACE = uuid.UUID("3f1c2a9e-6d4b-4f0a-9b7e-2c5d8e1f4a60")


def derive_seed(seed: int, name: str) -> int:
    """A 64-bit seed for the stream `name`, the same on every machine and in every process."""
    digest = hashlib.sha256(f"{seed}:{name}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


class RandomStreams:
    """One independent random.Random per name, all derived from one seed."""

    def __init__(self, seed: int) -> None:
        self.seed = seed
        self._streams: dict[str, random.Random] = {}

    def stream(self, name: str) -> random.Random:
        """The generator for `name` (created on first use, then reused)."""
        generator = self._streams.get(name)
        if generator is None:
            generator = random.Random(derive_seed(self.seed, name))
            self._streams[name] = generator
        return generator


class IdFactory:
    """Unique IDs (UUID strings) that are the same for the same seed and run name."""

    def __init__(self, seed: int, run: str) -> None:
        self._prefix = f"{seed}:{run}"
        self._counters: dict[str, int] = {}

    def new(self, kind: str) -> str:
        """The next ID for this kind of record ("call", "trip", "event", ...)."""
        number = self._counters.get(kind, 0) + 1
        self._counters[kind] = number
        return str(uuid.uuid5(_ID_NAMESPACE, f"{self._prefix}:{kind}:{number}"))
