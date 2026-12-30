"""Reads the CPU, the motherboard, the RAM, the drives and Linux itself."""
import base64
import os
import re

from .computer import NotReadable

DRIVES, NVME = "sys/block", "sys/class/nvme"
START_LIST = "sys/firmware/efi/efivars"
RAM_MEMORY = "sys/bus/i2c/drivers/spd5118"
HELPERS = ("nvidia-smi", "dmidecode", "dmesg", "smartctl", "efibootmgr", "tpm2_readclock")
STRESS_PROGRAMS = ("furmark", "FurMark", "gpu_burn", "gpu-burn", "glmark2", "vkmark")


def as_text(raw):
    """Bytes in the form that fits into JSON. None stays None."""
    return None if raw is None else base64.b64encode(raw).decode("ascii")


def cpu(computer):
    text = computer.text("proc/cpuinfo")
    if text is None:
        raise NotReadable("The file /proc/cpuinfo cannot be read")
    found = dict(re.findall(r"^(model name|cpu cores|siblings)[ \t]*:[ \t]*(\S.*)$", text, re.M))
    return {name: found[name].strip() if name in found else None for name in ("model name", "cpu cores", "siblings")}


def board(computer):
    return {name: computer.text("sys/class/dmi/id/" + name)
            for name in ("board_vendor", "board_name", "board_serial", "bios_version", "bios_date")}


def memory_table(computer):
    return computer.output("dmidecode", "-t", "memory")


def ram_memory(computer):
    """What each stick stores about itself. Only the folders of sticks have a file with the name eeprom."""
    places = ["%s/%s/eeprom" % (RAM_MEMORY, name) for name in computer.names(RAM_MEMORY)]
    return [as_text(computer.data(place)) for place in places if os.path.lexists(computer.path(place))]


def nvme_names(computer):
    """A PC without an NVMe drive can have no such folder. So this is an empty list and not a failed reading."""
    if not os.path.lexists(computer.path(NVME)):
        return []
    return [name for name in computer.names(NVME) if name.startswith("nvme")]


def nvme_drives(computer):
    return [{"name": name, "model": computer.text("%s/%s/model" % (NVME, name)),
             "serial": computer.text("%s/%s/serial" % (NVME, name)),
             "current_link_speed": computer.text("%s/%s/device/current_link_speed" % (NVME, name)),
             "current_link_width": computer.text("%s/%s/device/current_link_width" % (NVME, name)),
             "size": computer.text("%s/%sn1/size" % (DRIVES, name))} for name in nvme_names(computer)]


def other_drives(computer):
    return [{"name": name, "model": computer.text("%s/%s/device/model" % (DRIVES, name)),
             "size": computer.text("%s/%s/size" % (DRIVES, name)),
             "usb": "/usb" in os.path.realpath(computer.path(DRIVES + "/" + name))}
            for name in computer.names(DRIVES) if name.startswith("sd")]


def start_list(computer):
    """What the motherboard remembers to start from. Each entry has 4 hexadecimal digits."""
    entries = [(re.match("Boot([0-9A-F]{4})-", name), name) for name in computer.names(START_LIST)]
    return [{"number": found[1], "data": as_text(computer.data(START_LIST + "/" + name))}
            for found, name in entries if found]


def partitions(computer):
    return computer.names("dev/disk/by-partuuid")


def system_log(computer):
    return computer.output("dmesg")


def boot_options(computer):
    text = computer.text("proc/cmdline")
    if text is None:
        raise NotReadable("The file /proc/cmdline cannot be read")
    return text


def programs(computer):
    return [name for name in HELPERS + STRESS_PROGRAMS if computer.has_program(name)]


def full_rights(_):
    return os.geteuid() == 0
