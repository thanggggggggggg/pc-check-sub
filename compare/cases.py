"""Simulated PCs that the old tests do not have.

M1 to M16 are the cases where a missing reading gives another answer than in the old tool. The user approved
them on 2026-12-29, see the list of readings and questions of the plan. N1 and N2 are two rules that the user
changed on the same day. The other cases are answers that no old test gives: a second look at a box, "no" and
"cannot check" to each question, and an expired warranty of a UPS that has not arrived.
"""
import os
import shutil

GPU = "/sys/devices/bridge/gpu/"
BOARD = "/sys/class/dmi/id/"
START_ENTRY = "/sys/firmware/efi/efivars/Boot0007-8be4df61-93ca-11d2-aa0d-00e098032b8c"


def _remove(path):
    return lambda pc: os.remove(pc.root + path)


def _no_core_count(pc):
    pc.write("/proc/cpuinfo", "model name\t: AMD Ryzen Threadripper PRO 9965WX 24-Cores\n")


def _no_stick_size(pc):
    pc.sticks[1]["size"] = "Unknown"


def _no_link_speed_under_load(pc):
    pc.smi["pcie.link.gen.gpucurrent"] = None


def _no_channel_of_one_stick(pc):
    real = pc.run_command

    def run_command(*command):
        answer = real(*command)
        return answer.replace("P0 CHANNEL 1", "Unknown") if command[0] == "dmidecode" else answer
    pc.run_command = run_command


def _temperature_only_once(pc):
    """The sensor is gone after the first measurement of the heat test."""
    def value():
        shutil.rmtree(pc.root + "/sys/class/hwmon", ignore_errors=True)
        return "78"
    pc.smi["temperature.gpu"] = value


def _empty_log(pc):
    pc.dmesg = ""


def _no_start_entry(pc):
    os.makedirs(pc.root + START_ENTRY)      # a folder cannot be read like a file


def _one_stick_date_and_no_table(pc):
    pc.programs.discard("dmidecode")
    pc.stick_dates((26, 41))


def _no_drive_list(pc):
    shutil.rmtree(pc.root + "/sys/block")


def _device_without_class(pc):
    pc.write("/sys/bus/pci/devices/0000:02:00.0/vendor", "0x10de")


MISSING = {
    "M1": _remove(GPU + "device"),
    "M2": _remove(GPU + "vendor"),
    "M3": _no_core_count,
    "M4": _remove(BOARD + "board_vendor"),
    "M5": _no_stick_size,
    "M6": _remove("/sys/class/nvme/nvme0/model"),
    "M7": _no_link_speed_under_load,
    "M8": _remove(BOARD + "bios_version"),
    "M9": _no_channel_of_one_stick,
    "M10": _temperature_only_once,
    "M11": _empty_log,
    "M12": _no_start_entry,
    "M13": _one_stick_date_and_no_table,
    "M14": _remove("/proc/cmdline"),
    "M15": _no_drive_list,
    "M16": _device_without_class,
}
ONLY_READINESS = ("M14",)



def _no_number_on_the_case(pc):
    pc.boxes["CASE"] = "none"


def _one_wrong_part_number(pc):
    pc.sticks[0]["model"], pc.sticks[1]["model"] = "OTHER123", "Unknown"


CHANGED_RULES = {       # how the PC is, and what the user answers. All other answers are yes
    "N1": (_no_number_on_the_case, {"sticker on the CASE itself show": "n", "number that is on the CASE": "none"}),
    "N2": (_one_wrong_part_number, {}),
}

WRONG_BOX = "1790000000099"
SECOND_LOOKS = {        # the answers to "type every character of the number on the box"
    "second-look-right": ["1790000000028"],
    "second-look-wrong-twice": ["1790000000098", "1790000000097"],
}


def _nothing(pc):
    """The PC that is OK."""


def _no_part_numbers(pc):
    for stick in pc.sticks:
        stick["model"] = "Unknown"


def _other_maker(pc):
    for stick in pc.sticks:
        stick["maker"] = "SK Hynix"


def _change(name, value):
    return lambda pc: setattr(pc, name, value)


def _hidden_gpu_number(pc):
    pc.smi["serial"] = "[N/A]"


def _hidden_stick_number(pc):
    pc.sticks[1]["serial"] = "00000000"


def _expired_ups(pc):
    pc.boxes["UPS WARRANTY"] = "EXPIRED"


QUESTIONS = {       # when it is asked, and a part of the old question
    "gpu-slot": (_nothing, "Is the GPU in the slot"), "gpu-cable": (_nothing, "GPU power cable the PSU's own"),
    "gpu-invoice": (_nothing, "also show GPU serial"), "gpu-part-number": (_change("board", "N/A"), "does not report the board part number"),
    "board-power": (_nothing, "Are motherboard power sockets"), "psu-label": (_nothing, "Does the power supply (PSU) label"),
    "cooler-model": (_nothing, "Is the CPU cooler a"), "case-model": (_nothing, "Is the case a"), "ups-label": (_nothing, "Does the UPS label"),
    "ups-plug": (_nothing, "Is the PC plugged into the UPS"), "ups-battery": (_nothing, "Did the PC stay on while"),
    "ram-part-number": (_no_part_numbers, "Do both RAM stickers show part number"), "ram-maker": (_other_maker, "The sticks report this maker"),
    "promise": (_nothing, "say that all parts are new"), "ups-arrived": (_nothing, "Has the UPS arrived"),
    "gpu-sticker": (_hidden_gpu_number, "sticker on the GPU itself show"), "ssd-sticker": (
        _remove("/sys/class/nvme/nvme0/serial"), "sticker on the SSD itself show"),
    "board-sticker": (_remove(BOARD + "board_serial"), "sticker on the MOTHERBOARD itself show"),
    "ram-sticker": (_hidden_stick_number, "sticker on the RAM 2 itself show"),
    **{name.lower() + "-sticker": (_nothing, "sticker on the %s itself show" % name) for name in ("CPU", "PSU", "COOLER", "CASE", "UPS")},
}
LATE_UPS = {        # the user corrects the expired warranty of a UPS that has not arrived
    "late-ups-expired": "EXPIRED", "late-ups-corrected": "2028-12-28",
}


def run_all(module):
    """Run the old tool on each case. 'module' is the file of the old tests, with a recorder in its class Run."""
    for name, change in MISSING.items():
        _run(module, name, change, args=["--ready"] if name in ONLY_READINESS else ())
    for name, (change, answer) in CHANGED_RULES.items():
        _run(module, name, change, answer)
    for name, looks in SECOND_LOOKS.items():
        def change(pc):
            pc.boxes["GPU"] = WRONG_BOX
        _run(module, name, change, answer={"every character of the S/N on the GPU BOX": list(looks)})


    for name, (change, question) in QUESTIONS.items():
        _run(module, "no-" + name, change, {question: "n"})
        _run(module, "unknown-" + name, change, {question: ""})
    for name, date in LATE_UPS.items():
        _run(module, name, _expired_ups, {"Has the UPS arrived": "n", "UPS warranty:": date, "Your choice": ["1", ""]})


def _run(module, name, change, answer=None, args=()):
    pc = module.PC()
    pc.case = name
    try:
        change(pc)
        module.Run(pc, answer, args)
    finally:
        shutil.rmtree(pc.root)
