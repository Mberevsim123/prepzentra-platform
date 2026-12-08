"""Nigerian geopolitical reference data (codes are stored; labels are for display)."""

from __future__ import annotations

from typing import Literal

REGION_STATES: dict[str, tuple[str, ...]] = {
    "NORTH_CENTRAL": ("BENUE", "FCT", "KOGI", "KWARA", "NASARAWA", "NIGER", "PLATEAU"),
    "NORTH_EAST": ("ADAMAWA", "BAUCHI", "BORNO", "GOMBE", "TARABA", "YOBE"),
    "NORTH_WEST": ("JIGAWA", "KADUNA", "KANO", "KATSINA", "KEBBI", "SOKOTO", "ZAMFARA"),
    "SOUTH_EAST": ("ABIA", "ANAMBRA", "EBONYI", "ENUGU", "IMO"),
    "SOUTH_SOUTH": ("AKWA_IBOM", "BAYELSA", "CROSS_RIVER", "DELTA", "EDO", "RIVERS"),
    "SOUTH_WEST": ("EKITI", "LAGOS", "OGUN", "ONDO", "OSUN", "OYO"),
}
REGIONS: tuple[str, ...] = tuple(REGION_STATES)
STATES: tuple[str, ...] = tuple(sorted(s for states in REGION_STATES.values() for s in states))

Region = Literal["NORTH_CENTRAL", "NORTH_EAST", "NORTH_WEST", "SOUTH_EAST", "SOUTH_SOUTH", "SOUTH_WEST"]
State = Literal[
    "ABIA", "ADAMAWA", "AKWA_IBOM", "ANAMBRA", "BAUCHI", "BAYELSA", "BENUE", "BORNO", "CROSS_RIVER", "DELTA",
    "EBONYI", "EDO", "EKITI", "ENUGU", "FCT", "GOMBE", "IMO", "JIGAWA", "KADUNA", "KANO", "KATSINA", "KEBBI",
    "KOGI", "KWARA", "LAGOS", "NASARAWA", "NIGER", "OGUN", "ONDO", "OSUN", "OYO", "PLATEAU", "RIVERS", "SOKOTO",
    "TARABA", "YOBE", "ZAMFARA",
]

assert set(STATES) == set(State.__args__) and len(STATES) == 37  # 36 states + FCT  # type: ignore[attr-defined]
