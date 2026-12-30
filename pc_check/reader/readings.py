"""The fixed list of readings. The app can ask only for these names.

A new name also needs a line in the list of readings and questions of the plan.
"""
from . import devices, graphics, sensors, system
from .computer import AppIsGone, NotReadable

READINGS = {
    "graphics_cards": graphics.graphics_cards,
    "gpu_values": graphics.gpu_values,
    "gpu_board_number": graphics.gpu_board_number,
    "gpu_repaired_rows": graphics.gpu_repaired_rows,
    "gpu_cores": graphics.gpu_cores,
    "cpu": system.cpu,
    "board": system.board,
    "memory_table": system.memory_table,
    "ram_memory": system.ram_memory,
    "nvme_drives": system.nvme_drives,
    "ssd_health": devices.ssd_health,
    "ssd_test_log": devices.ssd_test_log,
    "other_drives": system.other_drives,
    "start_list": system.start_list,
    "partitions": system.partitions,
    "tpm_clock": devices.tpm_clock,
    "system_log": system.system_log,
    "boot_options": system.boot_options,
    "cpu_temperature": sensors.cpu_temperature,
    "programs": system.programs,
    "full_rights": system.full_rights,
    "heat_sample": graphics.heat_sample,
}
IN_SNAPSHOT = tuple(name for name in READINGS if name != "heat_sample")
SNAPSHOT_FORM = 1


def read(computer, name):
    """The answer for one name: {"value": ...}, or {"missing": the reason in simple words}."""
    if not isinstance(name, str) or name not in READINGS:
        return {"missing": "The reader does not know this name"}
    try:
        return {"value": READINGS[name](computer)}
    except NotReadable as reason:
        return {"missing": str(reason)}
    except AppIsGone:
        raise
    except Exception as error:      # one strange value must not end the whole check
        return {"missing": "The reader could not understand the answer of this PC (%s)" % type(error).__name__}


def snapshot(ask, taken):
    """All readings of one PC in one form. 'ask' gives the answer for a name, 'taken' is the date and time."""
    return {"form": SNAPSHOT_FORM, "taken": taken, "readings": {name: ask(name) for name in IN_SNAPSHOT}}
