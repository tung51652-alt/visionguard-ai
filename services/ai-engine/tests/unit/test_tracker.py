import numpy as np
import pytest

from visionguard_ai.perception.tracker import BotSortAdapter


def test_botsort_keeps_distinct_ids_for_two_moving_detections():
    pytest.importorskip("boxmot")
    tracker = BotSortAdapter()
    frame = np.zeros((180, 320, 3), dtype=np.uint8)
    keypoints = np.zeros((2, 17, 3), dtype=np.float32)
    track_ids = []

    for offset in range(4):
        detections = np.array(
            [
                [20 + offset, 30, 70 + offset, 140, 0.95, 0],
                [170 - offset, 40, 220 - offset, 150, 0.92, 0],
            ],
            dtype=np.float32,
        )
        matches = tracker.update(detections, keypoints, frame)
        assert {match.detection_index for match in matches} == {0, 1}
        ordered_matches = sorted(matches, key=lambda match: match.detection_index)
        track_ids.append(tuple(match.native_track_id for match in ordered_matches))

    assert len(set(track_ids[0])) == 2
    assert track_ids == [track_ids[0]] * 4
