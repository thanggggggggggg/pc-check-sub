"""Reads the graphics card: from the list of PCI devices, and from the NVIDIA driver."""
import ctypes
import os
import re

from .computer import NotReadable, TookTooLong
from .sensors import cpu_temperature_or_none

PCI = "sys/bus/pci/devices"
GRAPHICS_CLASS = "0x03"
CSV = "--format=csv,noheader,nounits"

# The name of each value, and the spellings that different drivers use for it.
VALUES = {
    "name": ("name",),
    "memory.total": ("memory.total",),
    "power.default_limit": ("power.default_limit",),
    "ecc.mode.current": ("ecc.mode.current",),
    "serial": ("serial",),
    "ecc.errors.uncorrected.aggregate.total": ("ecc.errors.uncorrected.aggregate.total",),
    "ecc.errors.corrected.aggregate.total": ("ecc.errors.corrected.aggregate.total",),
    "driver_version": ("driver_version", "kmd_version"),
    "vbios_version": ("vbios_version",),
}
HEAT_VALUES = {
    "temperature.gpu": ("temperature.gpu",),
    "power.draw": ("power.draw", "power.draw.instant"),
    "pcie.link.gen.gpucurrent": ("pcie.link.gen.gpucurrent", "pcie.link.gen.current"),
    **{why: ("clocks_event_reasons." + why, "clocks_throttle_reasons." + why)
       for why in ("hw_thermal_slowdown", "hw_power_brake_slowdown", "sw_thermal_slowdown")},
}
REPAIRED_ROWS = "remapped_rows.correctable,remapped_rows.uncorrectable,remapped_rows.failure"


def graphics_cards(computer):
    """Each graphics card, and each device that does not say what it is."""
    cards = []
    for address in computer.names(PCI):
        place = os.path.join(PCI, address)
        maker, kind = computer.text(place + "/vendor"), computer.text(place + "/class")
        if maker is None or kind is None or kind.startswith(GRAPHICS_CLASS):
            # The slot is the parent folder of the card. The card itself is a link into another folder.
            slot = os.path.dirname(os.path.realpath(computer.path(place)))
            cards.append({
                "address": address, "vendor": maker, "device": computer.text(place + "/device"), "class": kind,
                "subsystem_vendor": computer.text(place + "/subsystem_vendor"),
                "current_link_width": computer.text(place + "/current_link_width"),
                "max_link_speed": computer.text(place + "/max_link_speed"),
                "slot_max_link_speed": computer.text(os.path.join(slot, "max_link_speed"))})
    return cards


def _ask_driver(computer, spellings):
    """One value of card 0, or None. An answer like [N/A] is no value."""
    for name in spellings:
        answer = computer.run("nvidia-smi", "-i", "0", "--query-gpu=" + name, CSV)
        if answer and not answer.startswith("["):
            return answer.splitlines()[0].strip()
    return None


def gpu_values(computer):
    if not computer.has_program("nvidia-smi"):
        raise NotReadable("The program nvidia-smi is not installed. It comes with the NVIDIA driver")
    return {name: _ask_driver(computer, spellings) for name, spellings in VALUES.items()}


def gpu_board_number(computer):
    found = re.search(r"Board Part Number[ \t]*:[ \t]*(\S+)", computer.output("nvidia-smi", "-i", "0", "-q"))
    if not found:
        raise NotReadable("The NVIDIA driver does not report the board part number")
    return found[1]


def gpu_repaired_rows(computer):
    answer = computer.output("nvidia-smi", "-i", "0", "--query-remapped-rows=" + REPAIRED_ROWS, CSV)
    if not answer or answer.startswith("["):
        raise NotReadable("The NVIDIA driver does not report repaired memory rows")
    return answer.splitlines()[0].strip()


def gpu_cores(_):
    """The driver library knows the number of cores. nvidia-smi does not show it."""
    cores = None
    try:
        library = ctypes.CDLL("libnvidia-ml.so.1")
        if library.nvmlInit_v2() == 0:
            try:
                cores = _count_cores(library)
            finally:
                library.nvmlShutdown()
    except (OSError, AttributeError):
        raise NotReadable("The library of the NVIDIA driver is not there, or it is too old") from None
    if cores is None:
        raise NotReadable("The NVIDIA driver does not report the number of cores")
    return cores


def _count_cores(library):
    card, cores = ctypes.c_void_p(), ctypes.c_uint()
    if library.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(card)) != 0:
        return None
    return cores.value if library.nvmlDeviceGetNumGpuCores(card, ctypes.byref(cores)) == 0 else None


def heat_sample(computer):
    """One measurement of the heat test. If the driver hangs, the temperature of the CPU still counts."""
    sample = {"cpu_temperature": cpu_temperature_or_none(computer), **dict.fromkeys(HEAT_VALUES)}
    try:
        for name, spellings in HEAT_VALUES.items():
            sample[name] = _ask_driver(computer, spellings)
    except TookTooLong:
        pass        # this value and the next ones stay empty
    return sample
