import numpy as np
from test_tracking_and_diagnostics import observations

from mirror_moon.domain import Event
from mirror_moon.features import FeatureExtractor
from mirror_moon.occlusion import hand_matte
from mirror_moon.render import glass_mesh, shard_mesh


def open_hand(x):
    points = [(x, 186), (x - 30, 157), (x - 44, 143), (x - 57, 123), (x - 67, 112)]
    for dx in (-42, -14, 14, 42):
        points.extend(
            (x + round(dx * spread), y) for spread, y in ((1, 110), (1.25, 83), (1.55, 57), (1.6, 34))
        )
    return points


def test_distinct_fingers_and_soft_light_on_both_hands():
    rgb = np.full((220, 440, 3), 140, np.uint8)
    matte = hand_matte(rgb, [open_hand(100), open_hand(334)])
    for x in (100, 334):
        assert matte[143, x, 0] > 245
        assert matte[55, x - 22, 0] > 235
        assert matte[55, x, 0] < 55 < matte[55, x, 1]
    assert not matte[:, 220].any()


def test_matte_bounds_and_invalid_frame():
    rgb = np.zeros((1080, 1920, 3), np.uint8)
    assert hand_matte(rgb, [open_hand(20)]).shape == (405, 720, 2)
    for invalid in ([], [(1, 1)] * 21, [(np.nan, 2)] * 21, [(1, 9e6)] * 21):
        assert hand_matte(rgb, [invalid]) is None
    assert hand_matte(rgb, ()) is None


def test_unassigned_silhouettes_cannot_cast_and_clear_on_loss():
    hands, pose = observations()
    hands.hand_landmarks[0] = hands.hand_landmarks[1]
    extractor = FeatureExtractor()
    f = extractor.extract(hands, pose, 1280, 720, 0.0, 0)
    assert not any(a.hand_valid for a in f.arms)
    prior = extractor.visual_hands
    assert len(prior) == 2
    hands.hand_landmarks.clear()
    extractor.extract(hands, pose, 1280, 720, 0.04, 1)
    assert extractor.visual_hands == () and len(prior) == 2


def test_glass_keeps_frozen_triangles_and_sorts_whole_cells():
    event = Event(42, "shatter", 1, 12.0, ((310.0, 200.0), (145.0, 0.45)), seed=26)
    mesh = shard_mesh(event, (290, 197))
    glass = glass_mesh(mesh).reshape(-1, 3, 10)
    assert np.all(np.diff(glass[:, 0, 8]) >= 0)
    assert np.all(glass[:, :, 6:8] == glass[:, 0:1, :2])
    assert np.all(glass[:, :, 8] == glass[:, 0:1, 8])
    assert np.all(glass[:, :, 9] == (1, 0, 0))
    assert sorted(t.tobytes() for t in glass[:, :, :6]) == sorted(t.tobytes() for t in mesh.reshape(-1, 3, 6))
