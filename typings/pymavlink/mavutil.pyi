"""Minimal stubs for pymavlink.mavutil."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Any, ClassVar, Protocol

class mavlink:
    EKF_ATTITUDE: ClassVar[int]
    EKF_VELOCITY_HORIZ: ClassVar[int]
    EKF_POS_HORIZ_ABS: ClassVar[int]
    EKF_CONST_POS_MODE: ClassVar[int]
    EKF_UNINITIALIZED: ClassVar[int]
    MAVLINK_MSG_ID_EKF_STATUS_REPORT: ClassVar[int]
    MAVLINK_MSG_ID_ESTIMATOR_STATUS: ClassVar[int]
    MAV_CMD_SET_MESSAGE_INTERVAL: ClassVar[int]
    MAV_CMD_DO_SET_MISSION_CURRENT: ClassVar[int]
    MAV_CMD_COMPONENT_ARM_DISARM: ClassVar[int]
    MAV_CMD_NAV_WAYPOINT: ClassVar[int]
    MAV_CMD_NAV_TAKEOFF: ClassVar[int]
    MAV_CMD_DO_CHANGE_SPEED: ClassVar[int]
    MAV_CMD_NAV_LOITER_UNLIM: ClassVar[int]
    MAV_CMD_USER_1: ClassVar[int]
    MAV_MODE_FLAG_CUSTOM_MODE_ENABLED: ClassVar[int]
    MAV_MODE_FLAG_SAFETY_ARMED: ClassVar[int]
    MAV_RESULT_ACCEPTED: ClassVar[int]
    MAV_RESULT_DENIED: ClassVar[int]
    MAV_PARAM_TYPE_REAL32: ClassVar[int]
    MAV_COMP_ID_AUTOPILOT1: ClassVar[int]
    MAV_COMP_ID_CAMERA: ClassVar[int]
    MAV_COMP_ID_GIMBAL: ClassVar[int]
    MAVLINK_MSG_ID_VFR_HUD: ClassVar[int]
    MAV_TYPE_GCS: ClassVar[int]
    MAV_TYPE_GIMBAL: ClassVar[int]
    MAV_TYPE_ADSB: ClassVar[int]
    MAV_TYPE_FIXED_WING: ClassVar[int]
    MAV_TYPE_ONBOARD_CONTROLLER: ClassVar[int]
    MAV_AUTOPILOT_ARDUPILOTMEGA: ClassVar[int]
    MAV_AUTOPILOT_INVALID: ClassVar[int]
    MAV_STATE_ACTIVE: ClassVar[int]

class MAVLinkMessage:
    """Typing-only stand-in for decoded MAVLink / DataFlash messages.

    Real pymavlink has no ``mavutil.MAVLinkMessage`` symbol (dialects expose
    ``MAVLink_message`` and per-message subclasses). Import this name only under
    ``TYPE_CHECKING``; never at runtime.
    """
    type: int
    autopilot: int
    def get_type(self) -> str: ...
    def get_srcSystem(self) -> int: ...
    def get_srcComponent(self) -> int: ...
    def to_dict(self) -> dict[str, Any]: ...
    def pack(self, mav: Any) -> bytes: ...

class mavlink_connection_protocol(Protocol):
    robust_parsing: bool
    def command_long_send(
        self, target_system: int, target_component: int, command: int,
        confirmation: int, param1: float, param2: float, param3: float,
        param4: float, param5: float, param6: float, param7: float,
    ) -> None: ...
    def command_ack_send(
        self, command: int, result: int, *args: Any, **kwargs: Any,
    ) -> None: ...
    def gps_input_send(self, *args: Any, **kwargs: Any) -> None: ...
    def heartbeat_send(
        self, type: int, autopilot: int, base_mode: int, custom_mode: int,
        system_status: int, mavlink_version: int = ...,
    ) -> None: ...
    def heartbeat_encode(
        self, type: int, autopilot: int, base_mode: int, custom_mode: int,
        system_status: int, mavlink_version: int = ...,
    ) -> MAVLinkMessage: ...
    def named_value_float_send(
        self, time_boot_ms: int, name: bytes | str, value: float,
    ) -> None: ...
    def statustext_send(
        self, severity: int, text: bytes, id: int = ..., chunk_seq: int = ...,
    ) -> None: ...
    def rc_channels_override_send(
        self, target_system: int, target_component: int, chan1_raw: int,
        chan2_raw: int, chan3_raw: int, chan4_raw: int, chan5_raw: int,
        chan6_raw: int, chan7_raw: int, chan8_raw: int,
    ) -> None: ...
    def mission_clear_all_send(
        self, target_system: int, target_component: int,
    ) -> None: ...
    def mission_count_send(
        self, target_system: int, target_component: int, count: int,
    ) -> None: ...
    def mission_item_int_send(self, *args: Any, **kwargs: Any) -> None: ...
    def gps_input_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def named_value_float_encode(
        self, *args: Any, **kwargs: Any,
    ) -> MAVLinkMessage: ...
    def attitude_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def vfr_hud_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def gps_raw_int_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def global_position_int_encode(
        self, *args: Any, **kwargs: Any,
    ) -> MAVLinkMessage: ...
    def command_long_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def scaled_pressure_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def raw_imu_encode(self, *args: Any, **kwargs: Any) -> MAVLinkMessage: ...
    def decode(self, data: bytes) -> MAVLinkMessage: ...
    def parse_char(self, data: bytes) -> MAVLinkMessage | None: ...

class mavfile(Protocol):
    mav: mavlink_connection_protocol
    target_system: int
    target_component: int
    def wait_heartbeat(self, timeout: float = ...) -> MAVLinkMessage | None: ...
    def probably_vehicle_heartbeat(self, msg: MAVLinkMessage) -> bool: ...
    def recv_match(
        self,
        condition: str | None = None,
        type: str | Sequence[str] | None = None,
        blocking: bool = False,
        timeout: float | None = None,
    ) -> MAVLinkMessage | None: ...
    def close(self) -> None: ...
    def set_mode_apm(self, mode: str | int, *args: Any, **kwargs: Any) -> None: ...
    def mode_mapping(self) -> dict[str, int]: ...
    def param_fetch_one(self, name: str) -> None: ...
    def param_set_send(
        self, name: str, value: float, parm_type: int = ...,
    ) -> None: ...

class DFReader:
    """DataFlash log reader returned by mavlink_connection for .BIN paths."""
    mav: mavlink_connection_protocol
    target_system: int
    target_component: int
    offset: int
    data_len: int
    offsets: dict[str, Any]
    formats: dict[str, Any]
    data_map: Any
    def wait_heartbeat(self, timeout: float = ...) -> MAVLinkMessage | None: ...
    def probably_vehicle_heartbeat(self, msg: MAVLinkMessage) -> bool: ...
    def recv_match(
        self,
        condition: str | None = None,
        type: str | Sequence[str] | None = None,
        blocking: bool = False,
        timeout: float | None = None,
    ) -> MAVLinkMessage | None: ...
    def close(self) -> None: ...
    def set_mode_apm(self, mode: str | int, *args: Any, **kwargs: Any) -> None: ...
    def mode_mapping(self) -> dict[str, int]: ...
    def param_fetch_one(self, name: str) -> None: ...
    def param_set_send(
        self, name: str, value: float, parm_type: int = ...,
    ) -> None: ...

def mavlink_connection(
    device: str,
    baud: int = ...,
    source_system: int = ...,
    source_component: int = ...,
    **kwargs: Any,
) -> mavfile: ...

# Module-level dict {mode_number: MODE_NAME} for ArduPlane (not a function).
mode_mapping_apm: dict[int, str]
