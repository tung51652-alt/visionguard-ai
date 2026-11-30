"""Stabilize per-track PPE observations."""


class PPEStateStabilizer:
    """Require repeated PPE observations before changing visible/event state."""

    def __init__(self, required_observations: int = 2) -> None:
        self.required_observations = required_observations
        self._candidates: dict[str, tuple[tuple[int, int, int, int], int]] = {}
        self._stable: dict[str, tuple[int, int, int, int]] = {}

    def observe(
        self, track_id: str, state: tuple[int, int, int, int]
    ) -> tuple[int, int, int, int] | None:
        candidate, count = self._candidates.get(track_id, (state, 0))
        count = count + 1 if candidate == state else 1
        self._candidates[track_id] = (state, count)
        current = self._stable.get(track_id)
        if count < self.required_observations and current != state:
            return None
        self._stable[track_id] = state
        return state
