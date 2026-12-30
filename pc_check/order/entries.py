"""Every section and entry of the order file, and what each value must be.

This is the only place in the code that names the entries. Later code uses these names.
"""
from typing import NamedTuple

# The kinds of value, in the words that a refused file shows.
TEXT = 'a text in quotation marks, like "DDR5"'
NUMBER = "a number without quotation marks, like 480 or 1.9"
YES_NO = "true or false, in small letters and without quotation marks"
TEXTS = 'a list of texts, like ["one", "two"]'
NUMBERS = "a list of numbers, like [64, 64]"


class Entry(NamedTuple):
    kind: str
    may_be_empty: bool = False
    may_be_0: bool = False
    pattern: str = ""       # the whole text must fit this
    allowed: str = ""       # the pattern in simple words
    size: int = 0           # the list has exactly this many values
    once: str = ""          # exactly one text of the list starts with this


_TEXT = Entry(TEXT)
_MAYBE_TEXT = Entry(TEXT, may_be_empty=True)
_TEXTS = Entry(TEXTS)
_MAYBE_TEXTS = Entry(TEXTS, may_be_empty=True)
_NUMBER = Entry(NUMBER)
_OVER = Entry(NUMBER, may_be_0=True)        # for warn_over and fail_over: 0 is a limit too
_YES_NO = Entry(YES_NO)

# Each of the 9 parts has these entries.
_EVERY_PART = {
    "warranty_min_years": _NUMBER,
    "warranty_max_years": _NUMBER,
    "warranty_by_serial": _YES_NO,
    "warranty_page": _TEXT,
    "warranty_link": Entry(TEXT, pattern="https://.*", allowed="a link that starts with https://"),
    "warranty_note": _TEXT,
    "label_brand": _TEXT,
    "label_lines": Entry(TEXTS, once="S/N"),
    "label_looks_like": _TEXT,
    "label_where": _TEXT,
    "label_how_sure": _MAYBE_TEXT,
    "label_tip": _MAYBE_TEXT,
}

SECTIONS = {
    "gpu": {
        "name": _TEXT,
        "hardware_id": Entry(TEXT, pattern="[0-9a-f]{4}", allowed="4 characters, each one 0-9 or a-f"),
        "driver_name": _TEXT,
        "wrong_driver_words": _MAYBE_TEXTS,
        "board_number_start": _TEXT,
        "wrong_board_number_starts": _MAYBE_TEXTS,
        "min_memory_mib": _NUMBER,
        "max_memory_mib": _NUMBER,
        "cores": _NUMBER,
        "power_watts": _NUMBER,
        "power_plug": _MAYBE_TEXT,
        "ecc_memory": _YES_NO,
        "driver_hint": _MAYBE_TEXT,
        "min_power_limit_watts": _NUMBER,
        "link_width_lanes": _NUMBER,
        "min_link_speed_gts": _NUMBER,
        "min_load_pcie_gen": _NUMBER,
        "full_load_watts": _NUMBER,
        "min_full_load_percent": _NUMBER,
        "warn_over_corrected_errors": _OVER,
        "wrong_model_hint": _MAYBE_TEXT,
        **_EVERY_PART,
    },
    "ssd": {
        "name": _TEXT,
        "model_name": _TEXT,
        "wrong_model_words": _MAYBE_TEXTS,
        "min_size_tb": _NUMBER,
        "max_size_tb": _NUMBER,
        "min_link_speed_gts": _NUMBER,
        "link_width_lanes": _NUMBER,
        "warn_over_data_tb": _OVER,
        "fail_over_data_tb": _OVER,
        "warn_over_worn_percent": _OVER,
        "fail_over_worn_percent": _OVER,
        "warn_over_starts": _OVER,
        "warn_over_power_cuts": _OVER,
        **_EVERY_PART,
    },
    "cpu": {
        "name": _TEXT,
        "model_name": _TEXT,
        "wrong_model_words": _MAYBE_TEXTS,
        "cores": _NUMBER,
        "threads": _NUMBER,
        "warn_temp_c": _NUMBER,
        "max_temp_c": _NUMBER,
        "date_code_hint": _TEXT,
        **_EVERY_PART,
    },
    "motherboard": {
        "name": _TEXT,
        "model_start": _TEXT,
        "wrong_model_words": _MAYBE_TEXTS,
        "min_bios": Entry(TEXT, pattern="F[0-9]+[a-z]?", allowed="F, a number, and at most one small letter"),
        "gpu_slot": _TEXT,
        "power_sockets": _TEXTS,
        **_EVERY_PART,
    },
    "ram": {
        "name": _TEXT,
        "quotation_model": _MAYBE_TEXT,
        "quotation_model_hint": _TEXT,
        "stick_sizes_gb": Entry(NUMBERS, size=2),
        "memory_type": _TEXT,
        "memory_kind": _TEXT,
        "error_correction": _TEXT,
        "module_word": _TEXT,
        "min_rated_speed_mts": _NUMBER,
        "min_running_speed_mts": _NUMBER,
        "warn_over_date_gap_days": _OVER,
        **_EVERY_PART,
        "second_label_looks_like": _TEXT,
        "second_label_where": _TEXT,
    },
    "psu": {
        "name": _TEXT,
        "quotation_model": _MAYBE_TEXT,
        "quotation_model_hint": _TEXT,
        "power_watts": _NUMBER,
        "efficiency": _TEXT,
        **_EVERY_PART,
    },
    "cooler": {
        "name": _TEXT,
        "fans": _NUMBER,
        **_EVERY_PART,
    },
    "case": {
        "name": _TEXT,
        **_EVERY_PART,
    },
    "ups": {
        "name": _TEXT,
        "model_name": _TEXT,
        "power_va": _NUMBER,
        "power_watts": _NUMBER,
        "voltage_volts": _NUMBER,
        "wrong_model_hint": _MAYBE_TEXT,
        "full_log_events": Entry(NUMBER, may_be_0=True),
        "event_log_steps": _MAYBE_TEXT,
        "battery_test_seconds": _NUMBER,
        "shop_code_start": _MAYBE_TEXT,
        **_EVERY_PART,
    },
    "new_or_used": {
        "warn_over_hours": _OVER,
        "fail_over_hours": _OVER,
        "warn_over_age_days": _OVER,
    },
    "warranty_rules": {
        "warn_over_started_days": _OVER,
        "warn_over_late_days": _OVER,
        "seller_months": _NUMBER,
    },
    "heat_test": {
        "full_minutes": _NUMBER,
        "sample_seconds": _NUMBER,
    },
}

# In a section that has both entries, the first one must not be above the second one.
PAIRS = (
    ("min_memory_mib", "max_memory_mib"),
    ("min_size_tb", "max_size_tb"),
    ("warn_over_data_tb", "fail_over_data_tb"),
    ("warn_over_worn_percent", "fail_over_worn_percent"),
    ("warn_temp_c", "max_temp_c"),
    ("warranty_min_years", "warranty_max_years"),
    ("warn_over_hours", "fail_over_hours"),
)
