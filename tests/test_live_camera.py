"""The live camera: a camera that follows a flight in progress, drawing the frame of the
newest pose that arrived and never holding a read up for a pose that is not the newest."""
from __future__ import annotations

import threading

import numpy as np

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.live_camera import ArrivedPose, ExposedFrame, LiveCamera, NewestPose
from virtual_uav_camera.places import METRES_PER_DEGREE
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.settings import CameraMount, CameraSettings
from virtual_uav_camera.synthetic_camera import ArrayReader

WORLD_SIDE_PX = 4000
METRES_A_PIXEL = 1.0
NORTH_EDGE_BRIGHTNESS, SOUTH_EDGE_BRIGHTNESS = 250, 5
LOOKING_STRAIGHT_DOWN = CameraMount(
    field_of_view_deg=60.0, tilt_down_from_horizontal_deg=90.0, tilt_azimuth_body_deg=0.0,
    roll_about_boresight_deg=0.0)
WIDTH_PX, HEIGHT_PX = 640, 480
WIDER_THAN_THE_IMAGERY_HAS_DETAIL_FOR_PX = (2048, 1536)
AGL_M = 400.0
NORTH_OF_THE_ORIGIN_M = 1200.0
CLEARLY_BRIGHTER = 30.0
A_POSE_IS_WAITED_FOR_S = 0.05
LONGER_THAN_A_TEST_SHOULD_TAKE_S = 5.0


def _ground_brighter_to_the_north() -> ArrayReader:
    rows = np.linspace(NORTH_EDGE_BRIGHTNESS, SOUTH_EDGE_BRIGHTNESS, WORLD_SIDE_PX).astype(np.uint8)
    world: UInt8Array = np.repeat(
        np.repeat(rows[:, None], WORLD_SIDE_PX, axis=1)[:, :, None], 3, axis=2)
    return ArrayReader(world, METRES_A_PIXEL)


def _pose(north_m: float) -> Pose:
    return Pose(north_m / METRES_PER_DEGREE, 0.0, AGL_M)


def _camera(width_px: int = WIDTH_PX, height_px: int = HEIGHT_PX) -> LiveCamera:
    return LiveCamera(
        _ground_brighter_to_the_north(), CameraSettings(LOOKING_STRAIGHT_DOWN, width_px, height_px))


class _PosesInTheOrderTheyArrived:
    """Hands out the poses it was given, one a call, and none after the last."""

    def __init__(self, *arrived: ArrivedPose) -> None:
        self._arrived = list(arrived)
        self.taken = 0
        self.one_more_was_taken = threading.Event()
        self.closed = False

    def newest_pose(self, timeout_s: float) -> ArrivedPose | None:
        if not self._arrived:
            return None
        self.taken += 1
        self.one_more_was_taken.set()
        return self._arrived.pop(0)

    def close(self) -> None:
        self.closed = True


def _read(frame: ExposedFrame | None) -> ExposedFrame:
    assert frame is not None
    return frame


def test_each_frame_is_the_newest_pose_drawn_and_exposed_when_that_pose_arrived() -> None:
    frames = _camera().following(_PosesInTheOrderTheyArrived(
        ArrivedPose(_pose(0.0), arrived_s=10.0),
        ArrivedPose(_pose(NORTH_OF_THE_ORIGIN_M), arrived_s=10.5)), A_POSE_IS_WAITED_FOR_S)

    over_the_origin, north_of_it = _read(frames.read()), _read(frames.read())
    frames.close()

    assert over_the_origin.rgb.shape == (HEIGHT_PX, WIDTH_PX, 3)
    assert (over_the_origin.pose, over_the_origin.exposed_s) == (_pose(0.0), 10.0)
    assert (north_of_it.pose, north_of_it.exposed_s) == (_pose(NORTH_OF_THE_ORIGIN_M), 10.5)
    assert float(north_of_it.rgb.mean()) > float(over_the_origin.rgb.mean()) + CLEARLY_BRIGHTER


def test_the_next_frame_is_drawn_while_the_reader_still_has_this_one() -> None:
    poses = _PosesInTheOrderTheyArrived(
        ArrivedPose(_pose(0.0), arrived_s=10.0),
        ArrivedPose(_pose(NORTH_OF_THE_ORIGIN_M), arrived_s=10.5))
    frames = _camera().following(poses, A_POSE_IS_WAITED_FOR_S)

    _read(frames.read())
    poses.one_more_was_taken.clear()
    taken_without_another_read = poses.taken == 2 or poses.one_more_was_taken.wait(
        LONGER_THAN_A_TEST_SHOULD_TAKE_S)
    frames.close()

    assert taken_without_another_read and poses.taken == 2


def test_no_pose_is_no_frame_and_closing_the_frames_closes_the_poses() -> None:
    poses = _PosesInTheOrderTheyArrived()
    frames = _camera().following(poses, A_POSE_IS_WAITED_FOR_S)

    assert frames.read() is None
    assert not poses.closed
    frames.close()
    assert poses.closed
    assert frames.read() is None


def test_frames_closed_while_a_read_waits_for_a_pose_end_that_read_with_no_frame() -> None:
    frames = _camera().following(NewestPose(), LONGER_THAN_A_TEST_SHOULD_TAKE_S)
    read: list[ExposedFrame | BaseException | None] = []

    def read_a_frame() -> None:
        try:
            read.append(frames.read())
        except BaseException as raised:
            read.append(raised)

    reading = threading.Thread(target=read_a_frame)
    reading.start()
    frames.close()
    reading.join(LONGER_THAN_A_TEST_SHOULD_TAKE_S)

    assert read == [None]


def test_frames_closed_while_the_next_one_is_drawn_end_the_next_read_with_no_frame() -> None:
    poses = NewestPose()
    frames = _camera().following(poses, LONGER_THAN_A_TEST_SHOULD_TAKE_S)
    poses.arrived(_pose(0.0), arrived_s=1.0)
    _read(frames.read())

    frames.close()

    assert frames.read() is None


def test_a_frame_wider_than_the_imagery_has_detail_for_is_still_the_size_asked_for() -> None:
    width_px, height_px = WIDER_THAN_THE_IMAGERY_HAS_DETAIL_FOR_PX

    assert _camera(width_px, height_px).frame(_pose(0.0)).shape == (height_px, width_px, 3)


def test_the_newest_pose_is_handed_out_once_and_the_ones_before_it_are_dropped() -> None:
    poses = NewestPose()
    poses.arrived(_pose(0.0), arrived_s=1.0)
    poses.arrived(_pose(NORTH_OF_THE_ORIGIN_M), arrived_s=2.0)

    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) == ArrivedPose(
        _pose(NORTH_OF_THE_ORIGIN_M), arrived_s=2.0)
    assert poses.newest_pose(A_POSE_IS_WAITED_FOR_S) is None, "a pose is a frame once"


def test_a_pose_that_arrives_while_it_is_waited_for_is_handed_out_at_once() -> None:
    poses = NewestPose()
    handed_out: list[ArrivedPose | None] = []
    waiting = threading.Thread(
        target=lambda: handed_out.append(poses.newest_pose(LONGER_THAN_A_TEST_SHOULD_TAKE_S)))
    waiting.start()

    poses.arrived(_pose(0.0), arrived_s=3.0)
    waiting.join(LONGER_THAN_A_TEST_SHOULD_TAKE_S)

    assert handed_out == [ArrivedPose(_pose(0.0), arrived_s=3.0)]


def test_once_closed_no_pose_is_waited_for() -> None:
    poses = NewestPose()
    handed_out: list[ArrivedPose | None] = []
    waiting = threading.Thread(
        target=lambda: handed_out.append(poses.newest_pose(LONGER_THAN_A_TEST_SHOULD_TAKE_S)))
    waiting.start()

    poses.close()
    waiting.join(LONGER_THAN_A_TEST_SHOULD_TAKE_S)

    assert handed_out == [None]
    assert poses.newest_pose(LONGER_THAN_A_TEST_SHOULD_TAKE_S) is None
