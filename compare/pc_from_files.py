"""A made-up PC for the old tool: files, programs and devices that know only the saved readings of one check.

A value that the readings do not have is "not readable". It never comes from the computer that compares.
"""
import base64
import os

from compare.saved_check import CannotCompare
from pc_check.reader.graphics import HEAT_VALUES, PCI
from pc_check.reader.sensors import SENSORS
from pc_check.reader.system import DRIVES, NVME, RAM_MEMORY, START_LIST

START_LIST_ID = "8be4df61-93ca-11d2-aa0d-00e098032b8c"      # every entry of a start list has it in its name
SENSOR = SENSORS + "/hwmon0"
HEALTH_PAGE, TEST_PAGE = 2, 6       # the two logs of an SSD
HEAT_NAMES = {spelling: name for name, spellings in HEAT_VALUES.items() for spelling in spellings}


def _raw(text):
    return base64.b64decode(text) if text else None


class PCFromFiles:
    """'root' is an empty folder. 'samples' are the measurements of the heat test, 'log' is the system log that was read last."""

    def __init__(self, root, readings, samples, log):
        self.root, self.readings, self.samples, self.log = root, readings, samples, log
        self.measured, self.sample = 0, {}      # of the heat test
        self._write_cards()
        self._write_drives()
        self._write_system()

    def value(self, name):
        """The value of a reading, or None."""
        return self.readings.get(name, {}).get("value")

    def device(self, name, drive):
        """What the readings have about one drive, in a table with the names of all drives."""
        return (self.value(name) or {}).get(drive)

    # ------------------------------------------------------------ Files

    def _path(self, *names):
        """A place in this PC. A name comes from a saved file, so it must not lead to another folder."""
        if any(name in ("", ".", "..") or "/" in name for name in names[1:]):
            raise CannotCompare("The file with the readings has a name of a device that no PC can have.")
        return os.path.join(self.root, *names)

    def _write(self, value, *names):
        """A file with this value. Without a value, there is no file."""
        if value is None:
            return
        path = self._path(*names)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "wb") as file:
            file.write(value if isinstance(value, bytes) else value.encode("utf-8", "replace"))

    def _write_device(self, real_folder, folder, name, values):
        """The folder of a device. The PC lists it in 'folder' as a link, and its real place is in 'real_folder'."""
        real = self._path(real_folder, name)
        os.makedirs(real)
        for file, value in values.items():
            self._write(value, real, *file.split("/"))
        os.makedirs(os.path.join(self.root, folder), exist_ok=True)
        os.symlink(real, self._path(folder, name))

    def _write_cards(self):
        for number, card in enumerate(self.value("graphics_cards") or ()):
            slot = "sys/devices/slot%d" % number        # the slot is the parent folder of the card
            files = ("vendor", "device", "class", "subsystem_vendor", "current_link_width", "max_link_speed")
            self._write_device(slot, PCI, card["address"], {name: card[name] for name in files})
            self._write(card["slot_max_link_speed"], slot, "max_link_speed")

    def _write_drives(self):
        for drive in self.value("nvme_drives") or ():
            self._write_device("sys/devices/nvme", NVME, drive["name"], {
                "model": drive["model"], "serial": drive["serial"], "device/current_link_speed": drive["current_link_speed"],
                "device/current_link_width": drive["current_link_width"]})
            self._write(drive["size"], DRIVES, drive["name"] + "n1", "size")
        for drive in self.value("other_drives") or ():
            self._write_device("sys/devices/usb1" if drive["usb"] else "sys/devices/ata1", DRIVES, drive["name"],
                               {"device/model": drive["model"], "size": drive["size"]})

    def _write_system(self):
        cpu = self.value("cpu") or {}
        self._write("".join("%s\t: %s\n" % pair for pair in cpu.items() if pair[1]) or None, "proc", "cpuinfo")
        self._write(self.value("boot_options"), "proc", "cmdline")
        for name, value in (self.value("board") or {}).items():
            self._write(value, "sys/class/dmi/id", name)
        for number, stick in enumerate(self.value("ram_memory") or ()):
            self._write(_raw(stick), RAM_MEMORY, "stick%02d" % number, "eeprom")
        for entry in self.value("start_list") or ():
            self._write_start_entry("Boot%s-%s" % (entry["number"], START_LIST_ID), _raw(entry["data"]))
        if self.value("partitions") is not None:
            os.makedirs(self._path("dev/disk/by-partuuid"))
            for name in self.value("partitions"):
                self._write("", "dev/disk/by-partuuid", name)
        self._write_temperature(self.value("cpu_temperature"))

    def _write_start_entry(self, name, data):
        if data is None:
            os.makedirs(self._path(START_LIST, name))       # it is in the list, and a folder cannot be read like a file
        self._write(data, START_LIST, name)

    def _write_temperature(self, value):
        self._write("k10temp", SENSOR, "name")
        self._write(value or "", SENSOR, "temp1_input")     # an empty file is not readable

    # ------------------------------------------------------------ Programs and devices

    def run(self, *command):
        """What this program printed on the real PC. None: it is not there, or it failed."""
        name, last = command[0], command[-1]
        if name == "nvidia-smi":
            return self._driver(*command[3:])
        if name == "smartctl":
            return (self.device("ssd_health", os.path.basename(last)) or {}).get("smartctl")
        return {"dmidecode": self.value("memory_table"), "dmesg": self.log}.get(name)

    def _driver(self, question, *_):
        """The answers of nvidia-smi. The values of the heat test are only there while it runs."""
        kind, _, name = question.partition("=")
        if kind == "-q":
            number = self.value("gpu_board_number")
            return number and "Board Part Number : %s" % number
        if kind == "--query-remapped-rows":
            return self.value("gpu_repaired_rows")
        return self.sample.get(HEAT_NAMES[name]) if name in HEAT_NAMES else (self.value("gpu_values") or {}).get(name)

    def ssd_log(self, name, page, _):
        """The bytes of one log of an SSD, or None."""
        logs = {HEALTH_PAGE: (self.device("ssd_health", name) or {}).get("log"), TEST_PAGE: self.device("ssd_test_log", name)}
        return _raw(logs[page])

    def clock_of_tpm(self):
        return _raw(self.value("tpm_clock")) or b""

    # ------------------------------------------------------------ The heat test

    def measure(self, _=None):
        """The next measurement of the heat test."""
        self.sample = self.samples[self.measured]
        self.measured += 1
        self._write_temperature(self.sample["cpu_temperature"])

    @property
    def heat_test_is_over(self):
        return self.measured >= len(self.samples)
