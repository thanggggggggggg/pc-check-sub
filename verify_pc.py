#!/usr/bin/env python3
"""Check that a newly built PC matches the quotation.

For each of the 9 parts it answers four questions: is it the right model, does the
serial number match, is it new, and is the warranty OK? It only says OK when every
answer has proof. For the warranty it shows the official page, and you look there.
"New" can never be proven. The script reads every sign of use that a part keeps, asks you
to look for the others, and says how strong the proof is.

Run on the NEW PC, in Linux (an installed Ubuntu with the NVIDIA driver):

    sudo python3 verify_pc.py --ready      is everything ready for the check?
    sudo python3 verify_pc.py              full check, with a 10 minute heat test
    sudo python3 verify_pc.py --minutes 0  skip the heat test (a full OK needs it)
    sudo python3 verify_pc.py --serials F  use another serial number list
    python3 verify_pc.py --demo ok         show an example result screen and page
                                           (also: notok, serial, used, incomplete)

Serial numbers: write them in serials.txt, in the same folder as this script.

You can stop at any time with Ctrl-C. Run it again in the same folder to continue:
your answers and the heat test are kept, and the parts are measured again.

It only reads information. It does not change any setting and sends nothing
over the network. It saves three files where you run it: a result page to open
in a web browser, a text report, and your progress.

Exit code: 0 = OK, 1 = NOT OK, 2 = NOT COMPLETE (something was not checked).
"""
import argparse
import collections
import ctypes
import datetime
import glob
import hashlib
import html
import json
import multiprocessing
import os
import re
import shutil
import signal
import struct
import subprocess
import sys
import textwrap
import time
import uuid

SYS = "/sys"
PROC = "/proc"
DEV = "/dev"

PASS, FAIL, WARN, NOT_EVALUATED, PENDING = "PASS", "FAIL", "WARN", "NOT_EVALUATED", "PENDING"
ACCEPTED = "ACCEPTED"           # not checked, and the user accepted that by name
WORST_FIRST = (FAIL, NOT_EVALUATED, PENDING, WARN, ACCEPTED, PASS)
MEASURED, LOOKED = "measured", "you looked"     # how an answer is known

GPU_WANTED = "2bb1"
NVIDIA_IDS = {
    "2bb1": "RTX PRO 6000 Blackwell Workstation Edition (600W)",
    "2bb2": "RTX PRO 6000D Blackwell (reduced version)",
    "2bb4": "RTX PRO 6000 Blackwell Max-Q (300W version)",
    "2bb5": "RTX PRO 6000 Blackwell Server Edition (no fans)",
    "2bb9": "RTX 6000D",
    "2bbc": "RTX PRO 6000D Blackwell Max-Q",
    "26b1": "RTX 6000 Ada (older, 48GB)",
    "2230": "RTX A6000 (older, 48GB)",
    "1e30": "Quadro RTX 6000/8000 (much older)",
    "2b85": "GeForce RTX 5090 (gaming card, 32GB)",
    "2684": "GeForce RTX 4090 (gaming card, 24GB)",
}
GPU_CORES = 24064
GPU_BOARD = "900-5G144"         # start of the board part number, seen on owners' cards
GPU_BOARD_MAXQ = "900-5G153"
# Cards with these maker IDs were made for another PC brand.
PC_BRANDS = {"0x17aa": "Lenovo", "0x103c": "HP", "0x1590": "HPE", "0x1028": "Dell"}
CPU_MAX_C = 95      # AMD maximum temperature for the 9965WX
MIN_BIOS = "F10"    # first GIGABYTE BIOS that names Threadripper PRO 9000-WX

HEAT_STEP = "Heat test"
FULL_HEAT_MINUTES = 10  # a shorter test does not warm up the water in the CPU cooler
GPU_FULL_WATTS = 480    # of 600
SAMPLE_SECONDS = 5  # time between two measurements in the heat test

# The 9 parts: name, what was ordered, and how a person can check the model and the
# serial number without this script.
PARTS = [
    ("GPU", "NVIDIA RTX PRO 6000 Blackwell Workstation, 96GB",
     ["Run: nvidia-smi", "Read the card name and the 600W limit."],
     ["Run: nvidia-smi -q", "Find Serial Number.", "Compare it with S/N on the box."]),
    ("SSD", "Samsung 9100 PRO 2TB",
     ["Run: lsblk -d -o MODEL,SIZE"],
     ["Run: lsblk -d -o MODEL,SERIAL", "Compare it with S/N on the box.",
      "The box may leave out the last character."]),
    ("CPU", "AMD Ryzen Threadripper PRO 9965WX, 24 cores",
     ["Run: lscpu", "Read Model name."],
     ["Look at the metal top of the CPU before the cooler goes on, or at a photo of it.",
      "Compare it with S/N on the box."]),
    ("Motherboard", "GIGABYTE TRX50 AI TOP",
     ["Run: sudo dmidecode -t baseboard"],
     ["Run: sudo dmidecode -s baseboard-serial-number",
      "Switch the PC off and find the small white barcode label on the board.",
      "Compare both with S/N on the box."]),
    ("RAM", "2 x 64GB V-Color DDR5-5600 ECC RDIMM",
     ["Run: sudo dmidecode -t memory", "Compare Part Number with your quotation."],
     ["Switch the PC off and read the sticker on each stick.",
      "Compare each one with S/N on its own package."]),
    ("PSU", "1600W Platinum",
     ["Read the label on the side of the PSU."],
     ["Find S/N on the metal side of the PSU.", "Compare it with S/N on the box."]),
    ("Cooler", "Thermaltake AW420",
     ["Read the name on the cooler or its box."],
     ["Look for a sticker with S/N on the cooler.", "Compare it with S/N on the box."]),
    ("Case", "Thermaltake CTE C750",
     ["Compare the case with the picture on its box."],
     ["Look for a sticker with S/N on the case.", "Compare it with S/N on the box."]),
    ("UPS", "APC SRV3KI-E, 3000VA / 2700W",
     ["Read the label. It must end with -E."],
     ["Find S/N on the top or back of the UPS.", "Compare it with S/N on the box."]),
]
QUESTIONS = (("Right model?", ""), ("Serial matches?", " serial"), ("New?", " new"), ("Warranty OK?", " warranty"))
ANSWERS = len(PARTS) * len(QUESTIONS)

# Checks that belong to the whole PC: name, and the areas it covers.
SETUP = [
    ("BIOS version", ("BIOS",)),
    ("GPU slot and cable", ("PCIe", "GPU slot", "GPU cable", "GPU settings")),
    ("GPU at full load", ("GPU load",)),
    ("GPU serial on the invoice", ("Invoice",)),
    ("Promise that all parts are new", ("Promise",)),
    ("CPU cooling", ("Cooling",)),
    ("Hardware errors", ("Stability",)),
    ("RAM speed and slots", ("RAM setup",)),
    ("SSD speed", ("SSD link",)),
    ("Other drives", ("Other drives",)),
    ("Motherboard power", ("Board power",)),
    ("UPS power", ("UPS power",)),
]
AREAS = [name + end for name, *_ in PARTS for _, end in QUESTIONS] + [a for _, areas in SETUP for a in areas]

# The warranty of each part: the usual full time in years (shortest, longest), and the official page.
# The contract also gives 36 months at the seller for every part.
# 'by_serial' means the page looks up one serial number. The other pages only show the rules, so the
# proof is the invoice. No maker offers a lookup for scripts, so the user opens the page.
Warranty = collections.namedtuple("Warranty", "years by_serial page url note")
WARRANTY = collections.OrderedDict([
    ("GPU", Warranty((3, 3), True, "NVIDIA warranty check", "https://enterprise-support.nvidia.com/s/rma-serial-check",
                     "The page may not find the number. That does not prove a problem: write NOT FOUND.")),
    ("SSD", Warranty((5, 5), True, "Samsung warranty checker", "https://www.samsung.com/us/support/warranty/",
                     "Choose Memory and Storage. The page may ask for a login or the model number.")),
    ("CPU", Warranty((3, 3), True, "AMD serial number lookup",
                     "https://www.amd.com/en/resources/support-articles/faqs/SNV-LUT.html",
                     "Boxed: AMD gives the warranty. If it shows no end date, write VALID. "
                     "Tray or OEM: the seller gives the warranty, not AMD. Write NOT FOUND.")),
    ("MOTHERBOARD", Warranty((3, 3), True, "GIGABYTE online warranty check",
                             "https://www.gigabyte.com/us/Support/Consumer/Warranty/Check",
                             "The time can be different in your country.")),
    ("RAM", Warranty((2, 3), False, "V-Color warranty rules", "https://v-color.com/pages/v-color-product-warranty",
                     "Standard sticks have 3 years, overclocking (OC) sticks have 2.")),
    ("PSU", Warranty((3, 12), False, "Cooler Master warranty periods", "https://www.coolermaster.com/en-eu/warranty/",
                     "Cooler Master gives V Platinum V2 12 years. The contract gives 36 months at the seller.")),
    ("COOLER", Warranty((1, 3), False, "Thermaltake warranty rules", "https://my.thermaltake.com/csWarranty.aspx",
                        "The time depends on your country.")),
    ("CASE", Warranty((3, 3), False, "Thermaltake warranty rules", "https://my.thermaltake.com/csWarranty.aspx",
                      "Damage from outside is not covered.")),
    ("UPS", Warranty((2, 2), True, "APC warranty check",
                     "https://www.se.com/us/en/work/support/product-support/ups-factory-warranty-information/",
                     "Not found? Leave out the S before the number. A new UPS can need 10 days to show up. "
                     "APC calls the date its best estimate.")),
])
WARRANTY_NAMES = tuple(part + " WARRANTY" for part in WARRANTY)
LATE_DAYS = 31              # an end date can be a little later than the full time, not more
OLD_STOCK_DAYS = 365        # a part made longer ago than this gets a warning
WIDTH = 68

# Signs of use. The answer to "New?" is made of these. 'fresh' and 'used' say what to expect, and 'check'
# is how a person can look at it without this script.
Sign = collections.namedtuple("Sign", "part name fresh used check")
SIGNS = collections.OrderedDict([
    ("gpu_rows", Sign("GPU", "Repaired memory rows", "0", "1 or more", "Run: nvidia-smi -q -d ROW_REMAPPER")),
    ("gpu_errors", Sign("GPU", "Memory errors", "0", "Any that was not corrected, or more than 100 corrected",
                        "Run: nvidia-smi -q -d ECC, and read the Aggregate part.")),
    ("gpu_box", Sign("GPU", "Sealed box", "the seal was whole when it was opened (you saw it, or a photo shows it)",
                     "the box was open before, or nobody can show it", "Ask for the box and the unboxing photo.")),
    ("gpu_look", Sign("GPU", "Contacts and power socket", "clean gold with at most one line from the build, clean black socket",
                      "many lines, dust in the fans, marks on the screws, brown or melted plastic",
                      "Switch the PC off. Look at the fans, the screws and the 16-pin plug with a light. "
                      "To see the gold contacts, ask the seller to take the card out.")),
    ("ssd_hours", Sign("SSD", "Time switched on", "Under 72 hours", "Over 720 hours",
                       "Run: sudo smartctl -A /dev/nvme0, line Power On Hours.")),
    ("ssd_data", Sign("SSD", "Data written and read", "Under 1 TB, 0% worn", "Over 10 TB, or more than 1% worn",
                      "Same command, lines Data Units Written, Data Units Read and Percentage Used.")),
    ("ssd_fit", Sign("SSD", "Counters fit together", "Yes", "More than 50 starts and also more starts than hours, or an old test with more hours than the counter",
                     "Run: sudo smartctl -a /dev/nvme0. Compare Power Cycles and the self-test log with the hours.")),
    ("ssd_faults", Sign("SSD", "Faults and power cuts", "0 faults, at most 20 power cuts", "Any fault, or many power cuts",
                        "Same command, lines Media Errors and Unsafe Shutdowns.")),
    ("cpu_date", Sign("CPU", "Date code", "Made less than 12 months ago", "Older",
                      "Read the 4 digits before the letters on the metal top, for example 2541. The cooler hides it, so use a photo.")),
    ("cpu_box", Sign("CPU", "Sealed box", "the seal was whole when it was opened (you saw it, or a photo shows it)",
                     "the box was open before, there is no box, or a photo shows old paste or scratches",
                     "Ask for the box and the photo from the build. A tray CPU has no box: get the warranty in writing.")),
    ("mb_start", Sign("Motherboard", "Old drives in its start list", "Only drives inside this PC", "Drives that are not here",
                      "Run: efibootmgr -v, and read the lines with HD(")),
    ("mb_time", Sign("Motherboard", "Powered-on time (TPM)", "Under 72 hours", "Many days",
                     "Run: sudo tpm2_readclock. Divide the number after clock by 3600000 to get hours.")),
    ("mb_made", Sign("Motherboard", "Date made", "Less than 12 months ago", "Older",
                     "Read the 4 digits after SN in the serial number: year and week.")),
    ("mb_look", Sign("Motherboard", "Screw holes, slots and sockets", "clean, no scratches, no dust",
                     "worn rings around the holes, dust in the slots, scratches, bent parts",
                     "Switch the PC off. Look at the screw holes and the empty slots with a light.")),
    ("ram_made", Sign("RAM", "Date made", "Less than 12 months ago, both about the same", "Older, or two very different dates",
                      "Look for a date or a week on the sticker of each stick.")),
    ("ram_look", Sign("RAM", "Gold contacts", "clean gold with at most one thin line from the build", "many lines, dull spots, dust",
                      "Switch the PC off. Ask the seller to take out one stick, and use a light.")),
    ("psu_look", Sign("PSU", "Sockets and fan", "no marks on the sockets, no dust in the fan",
                      "scratched sockets, dust in the fan, scratches near the screws", "Look at the back of the PC with a light.")),
    ("cooler_look", Sign("Cooler", "Radiator and fans", "straight clean fins, no dust", "dust between the fins, bent fins, old paste at the edge",
                         "Look at the radiator and at the edge of the CPU block with a light.")),
    ("case_look", Sign("Case", "Panels and screws", "no scratches, all screws there, film still on a panel", "scratches, missing or worn screws",
                       "Look at every side of the case.")),
    ("ups_made", Sign("UPS", "Date made", "Less than 12 months ago", "Older",
                      "Characters 3 to 6 of the serial number, for example 2620 in 9S2620. One more S in front? Leave it out first.")),
    ("ups_log", Sign("UPS", "Its own event log", "empty, or only a few events from the setup", "full: 10 events",
                     "On the UPS: press ENTER, go DOWN to the event log, press ENTER, and count until End. Do this before the battery test.")),
    ("ups_look", Sign("UPS", "Outside", "no dust, no scratches", "dust in the openings, scratches, used screws",
                      "Look at the front, the back and the sockets.")),
])
# How much the clean signs of a part can tell.
PROOF = {"SSD": "Strong", "GPU": "Medium", "Motherboard": "Medium", "UPS": "Medium"}    # the others: Weak
NEW_HOURS, USED_HOURS = 3 * 24, 30 * 24     # these limits are a judgement, not a rule of a maker
NEW_TB, USED_TB = 1, 10
LABELS = {PASS: "OK", FAIL: "NOT OK", WARN: "WARNING", PENDING: "LATER"}
COLORS = {PASS: "1;32", FAIL: "1;31", WARN: "1;33", NOT_EVALUATED: "1;33", PENDING: "1;36", ACCEPTED: "1;33"}
USE_COLOR = sys.stdout.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"

BOX_NUMBERS = ("GPU", "SSD", "UPS", "MOTHERBOARD", "RAM 1", "RAM 2", "PSU", "COOLER", "CASE", "CPU")
ORDER_TEXTS = ("PSU MODEL", "RAM MODEL")    # what the quotation says; the script does not know these
DATE_CODES = ("CPU DATE",)                  # year and week, for example 2541
LIST_NAMES = BOX_NUMBERS + ORDER_TEXTS + DATE_CODES + WARRANTY_NAMES     # every line of serials.txt

Result = collections.namedtuple("Result", "status area text todo how keys")

serial_list = {}    # name in the user's file -> serial number, text from the quotation, or warranty answer

# Kept between runs, see save_progress().
answers = {}        # question -> what the user answered or typed
accepted = set()    # (area, text) of each point the user accepted without a check
retype = set()      # numbers the user wants to type again, although they are in the list
heat = {}           # the last complete heat test: minutes, when, rows
progress_path = None
parts_now = {}      # serial numbers inside this PC, see identity()
progress_warned = False

steps = {}          # step number -> what that step found; running a step again replaces it
now = {}            # the step that is running


def begin(number):
    global now
    before = steps[number]["results"] if number in steps else []
    now = steps[number] = {
        "results": [],
        "before": before,   # until the step is finished again
        "serials": [],      # (part, on the box, on the part, status)
        "signs": [],        # (key in SIGNS, what was found, status, text)
        "proofs": [],       # (what, command, what it must show): to check this script with another program
        "warranties": [],   # (part, ends on, started, status, text)
        "log": []}


def found(kind):
    return [row for number in sorted(steps) for row in steps[number][kind]]


begin(0)


def paint(status, text=None, width=0):
    """Colour a status. The word is always shown, so it also works without colour."""
    text = (text or LABELS.get(status, status)).ljust(width)
    return "\033[%sm%s\033[0m" % (COLORS[status], text) if USE_COLOR else text


def say(text=""):
    print(text, flush=True)
    now["log"].append(re.sub(r"\033\[[\d;]*m", "", text))


def add(status, area, text, todo="", how=MEASURED, keys=(), quiet=False):
    """Record one result. 'keys' are the answers it depends on, so it can be asked again."""
    now["results"].append(Result(status, area, text, todo, how, tuple(keys)))
    if not quiet:
        say("  %s %s" % (paint(status, width=13), text))
    if keys:
        save_progress()


def info(text):
    say("  %s %s" % ("info".ljust(13), text))


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return ""


def run(*cmd):
    """Return the command output, or None if it is missing or failed."""
    if not shutil.which(cmd[0]):
        return None
    try:
        p = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           encoding="utf-8", errors="replace", timeout=60)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout.strip() if p.returncode == 0 else None


def number(text):
    m = re.search(r"\d+(\.\d+)?", text or "")
    return float(m.group()) if m else None


def smi(*names):
    """Ask nvidia-smi for one value. Extra names are spellings used by other drivers."""
    for name in names:
        out = run("nvidia-smi", "-i", "0", "--query-gpu=" + name, "--format=csv,noheader,nounits")
        if out and not out.startswith("["):     # [N/A], [Unknown Error] and so on
            return out.splitlines()[0].strip()
    return None


def type_text(question, enter_means):
    try:
        reply = input("  ? %s\n    Enter = %s: " % (question, enter_means)).strip()
    except EOFError:
        reply = ""
    return reply.encode("utf-8", "replace").decode("utf-8")


def text_for(key, name, question, enter_means, type_it=type_text):
    """A text the user gave before, or has in the list, or types now."""
    listed = serial_list.get(name, "")
    if key in retype:
        retype.discard(key)
        answers[key] = type_it(question, "keep " + listed if listed else enter_means) or listed
    elif key not in answers:
        answers[key] = listed or type_it(question, enter_means)
    return answers[key]


def choose(question, choices, words):
    """Return one of the values in 'words', or nothing. An answer that was given before is used again."""
    if question in answers:
        say("  ? " + question)
        return answers[question]
    reply = None
    while reply is None:
        try:
            reply = input("  ? %s\n    %s, Enter = cannot check: " % (question, choices)).strip().lower()
        except EOFError:
            reply = ""
        reply = words.get(reply) if reply else ""
    answers[question] = reply
    now["log"].append("  ? " + question)
    return reply


def yes_no(question):
    return choose(question, "y = yes, n = no", {"y": "y", "yes": "y", "n": "n", "no": "n"})


def ask(area, question, todo, no=FAIL, yes=PASS, keys=()):
    """Ask about something software cannot see. 'no' is the status for the answer no."""
    reply = yes_no(question)
    status = {"y": yes, "n": no}.get(reply, NOT_EVALUATED)
    word = {"y": "yes", "n": "NO"}.get(reply, "not checked")
    say("    %s your answer: %s" % (paint(status), word))
    add(status, area, "%s -> %s" % (question, word), "" if status == PASS else todo, LOOKED,
        (question,) + tuple(keys), quiet=True)
    return status


def order_text(name, question):
    """Text from the quotation: from the user's file, or typed now. Returns the text and its key."""
    key = "quotation " + name
    return text_for(key, name, question, "I do not know"), key


# ---------------------------------------------------------------- GPU

def gpu_cores():
    """Read the core count from the NVIDIA driver library."""
    try:
        nvml = ctypes.CDLL("libnvidia-ml.so.1")
        handle, cores = ctypes.c_void_p(), ctypes.c_uint()
        if nvml.nvmlInit_v2() != 0:
            return None
        try:
            if nvml.nvmlDeviceGetHandleByIndex_v2(0, ctypes.byref(handle)) != 0:
                return None
            if nvml.nvmlDeviceGetNumGpuCores(handle, ctypes.byref(cores)) != 0:
                return None
        finally:
            nvml.nvmlShutdown()
        return cores.value
    except (OSError, AttributeError):
        return None


def check_gpu():
    cards = []
    for dev in sorted(glob.glob(SYS + "/bus/pci/devices/*")):
        if read(dev + "/vendor") == "0x10de" and read(dev + "/class").startswith("0x03"):
            cards.append(dev)
    if not cards:
        add(FAIL, "GPU", "No NVIDIA graphics card found",
            "Ask the seller to check that the card is seated and its power cable is connected.")
        return
    if len(cards) > 1:
        add(FAIL, "GPU", "%d NVIDIA cards found, expected 1" % len(cards),
            "Ask the seller why there is more than one card.")

    dev = cards[0]
    gpu_id = read(dev + "/device")[2:]
    name = NVIDIA_IDS.get(gpu_id, "an NVIDIA card this script does not know")
    if gpu_id == GPU_WANTED:
        add(PASS, "GPU", "Hardware ID 10de:%s = %s" % (gpu_id, name))
    else:
        add(FAIL, "GPU", "Hardware ID 10de:%s = %s" % (gpu_id, name),
            "WRONG CARD. You ordered 10de:2bb1, RTX PRO 6000 Blackwell Workstation Edition.")

    check_gpu_maker(read(dev + "/subsystem_vendor"))
    if smi("name") is None:
        add(NOT_EVALUATED, "GPU", "Memory, power limit and core count: NVIDIA driver is not working",
            "Install the driver (Ubuntu: sudo ubuntu-drivers install), restart, run this again. "
            "This card needs the 'open' NVIDIA driver.")
    else:
        check_gpu_driver()

    # Connection to the motherboard. The slot is the parent of the card in /sys.
    width = number(read(dev + "/current_link_width"))
    slot = os.path.dirname(os.path.realpath(dev))
    speeds = [number(read(p + "/max_link_speed")) for p in (dev, slot)]
    if width is None or None in speeds:
        add(NOT_EVALUATED, "PCIe", "GPU slot speed could not be read", "Try a newer Ubuntu version.")
    elif width == 16 and min(speeds) >= 32:
        add(PASS, "PCIe", "GPU slot runs x16 and supports PCIe Gen5")
    else:
        add(FAIL, "PCIe", "GPU link is x%d, max %g GT/s (expected x16, 32 GT/s)" % (width, min(speeds)),
            "Reseat the card in slot PCIEX16_1, use no riser cable, set the slot to Gen5/Auto in BIOS.")


def check_gpu_maker(maker):
    if maker == "0x10de":
        add(PASS, "GPU", "Card maker ID is NVIDIA's own")
    elif maker in PC_BRANDS:
        add(WARN, "GPU", "This card was made for %s computers" % PC_BRANDS[maker],
            "Ask the seller who gives the warranty, and get it in writing.")
    elif maker:
        add(WARN, "GPU", "Card maker ID %s is not known to this script" % maker,
            "Ask the seller which company made this card and who gives the warranty.")
    else:
        add(NOT_EVALUATED, "GPU", "Card maker ID could not be read", "Try a newer Ubuntu version.")


def check_gpu_board():
    """The board part number is also printed on the box, as P/N."""
    m = re.search(r"Board Part Number\s*:\s*(\S+)", run("nvidia-smi", "-i", "0", "-q") or "")
    board = m.group(1) if m else ""
    if board.startswith(GPU_BOARD):
        add(PASS, "GPU", "Board part number %s is the Workstation card" % board)
    elif board.startswith(GPU_BOARD_MAXQ):
        add(FAIL, "GPU", "Board part number %s is the Max-Q card" % board, "WRONG CARD. Do not accept it.")
    elif re.search(r"\d", board):
        add(WARN, "GPU", "Board part number %s does not start with %s" % (board, GPU_BOARD),
            "Compare it with P/N on the box, and ask the seller to explain.")
    else:
        ask("GPU", "The driver does not report the board part number. Does the GPU box show a P/N that starts with %s?"
            % GPU_BOARD, "Send a photo of the box label to the seller, and ask which version of the card it is.", no=WARN)


def check_gpu_driver():
    name = smi("name")
    good = "RTX PRO 6000 Blackwell" in name and not re.search("Max-Q|Server", name)
    add(PASS if good else FAIL, "GPU", "Driver calls it: " + name,
        "" if good else "The name is not the Workstation Edition. Do not accept before this is explained.")

    check_gpu_board()
    mib = number(smi("memory.total"))
    if mib is None:
        add(NOT_EVALUATED, "GPU", "GPU memory size could not be read", "Reinstall the NVIDIA driver.")
    else:
        # A 96GB card shows a little less than 98304 MiB. The next smaller version has 84GB.
        good = 90000 <= mib <= 98304
        add(PASS if good else FAIL, "GPU", "Memory %d MiB (a 96GB card shows 90000-98304)" % mib,
            "" if good else "This is not a 96GB card.")

    cores = gpu_cores()
    if cores is None:
        add(NOT_EVALUATED, "GPU", "Core count could not be read", "Update the NVIDIA driver.")
    else:
        add(PASS if cores == GPU_CORES else FAIL, "GPU",
            "%d CUDA cores (expected %d)" % (cores, GPU_CORES),
            "" if cores == GPU_CORES else "Wrong or modified card.")

    watts = number(smi("power.default_limit"))
    if watts is None:
        add(NOT_EVALUATED, "GPU", "Power limit could not be read", "Update the NVIDIA driver.")
    else:
        add(PASS if watts >= 590 else FAIL, "GPU", "Default power limit %d W (expected 600)" % watts,
            "" if watts >= 590 else "300W means Max-Q. Ask the seller to explain.")

    ecc = smi("ecc.mode.current") or "not reported"
    if ecc == "Enabled":
        add(PASS, "GPU settings", "ECC memory protection is on")
    elif ecc == "Disabled":
        add(WARN, "GPU settings", "ECC memory protection is off",
            "Turn it on: sudo nvidia-smi -e 1, then restart.")
    else:
        add(NOT_EVALUATED, "GPU settings", "ECC memory protection: " + ecc, "Update the NVIDIA driver.")

    info("Driver %s, VBIOS %s" % (smi("driver_version", "kmd_version"), smi("vbios_version")))


# ---------------------------------------------------------------- CPU, motherboard, RAM, SSD

def check_cpu():
    info = read(PROC + "/cpuinfo")
    fields = dict(re.findall(r"^(model name|cpu cores|siblings)\s*:\s*(.+)$", info, re.M))
    name = fields.get("model name")
    if not name:
        add(NOT_EVALUATED, "CPU", "CPU name could not be read", "Try a newer Ubuntu version.")
        return
    good = "Threadripper PRO 9965WX" in name
    add(PASS if good else FAIL, "CPU", name, "" if good else "You ordered a Ryzen Threadripper PRO 9965WX.")
    cores, threads = fields.get("cpu cores"), fields.get("siblings")
    good = (cores, threads) == ("24", "48")
    add(PASS if good else FAIL, "CPU", "%s cores / %s threads (expected 24 / 48)" % (cores, threads),
        "" if good else "Load BIOS default settings; SMT and all cores must be on.")


def bios_rank(version):
    """F10a is a test version released before F10, so it ranks lower."""
    m = re.match(r"F(\d+)([a-z]?)$", version)
    return (int(m.group(1)), 0 if m.group(2) else 1) if m else None


def check_board():
    vendor, board = read(SYS + "/class/dmi/id/board_vendor"), read(SYS + "/class/dmi/id/board_name")
    if not board:
        add(NOT_EVALUATED, "Motherboard", "Motherboard name could not be read", "Read the name on the board or in the BIOS.")
        return
    good = "gigabyte" in vendor.lower() and board.startswith("TRX50 AI TOP")
    add(PASS if good else FAIL, "Motherboard", "%s / %s" % (vendor, board),
        "" if good else "You ordered a GIGABYTE TRX50 AI TOP.")
    if not good:
        return
    bios, date = read(SYS + "/class/dmi/id/bios_version"), read(SYS + "/class/dmi/id/bios_date")
    rank = bios_rank(bios)
    if rank is None:
        add(WARN, "BIOS", "BIOS %s (%s): version style not known to this script" % (bios, date),
            "Ask the seller to show on GIGABYTE's CPU support page that this BIOS supports the 9965WX.")
    elif rank >= bios_rank(MIN_BIOS):
        add(PASS, "BIOS", "BIOS %s (%s), %s or newer is needed" % (bios, date, MIN_BIOS))
    else:
        add(FAIL, "BIOS", "BIOS %s (%s) is older than %s" % (bios, date, MIN_BIOS),
            "Ask the seller to update the BIOS.")


def unknown(text):
    return (text or "").strip().lower() in ("", "unknown", "not specified", "other", "<out of spec>")


def ram_sticks(out):
    """The memory slots that have a stick in them, from the dmidecode text."""
    sticks = []
    for block in out.split("\n\n"):
        f = dict(re.findall(r"^\s+([^:\n]+): (.+)$", block, re.M))
        if "\nMemory Device\n" in block and number(f.get("Size")):
            f["GB"] = number(f["Size"]) / (1024 if "MB" in f["Size"] else 1)
            sticks.append(f)
    return sticks


def check_ram():
    out = run("dmidecode", "-t", "memory")
    if not out:
        add(NOT_EVALUATED, "RAM", "RAM details could not be read", "Run: sudo apt install dmidecode")
        return
    sticks = ram_sticks(out)
    sizes = [int(s["GB"]) for s in sticks]
    good = sizes == [64, 64]
    add(PASS if good else FAIL, "RAM", "Sticks found (GB): %s (expected [64, 64])" % sizes,
        "" if good else "Reseat the RAM, or the seller installed the wrong sticks.")
    if not sticks:
        return

    for s in sticks:
        info("%s | %s | %s | %s" % (s.get("Bank Locator"), s.get("Locator"),
                                    s.get("Manufacturer"), s.get("Part Number")))
    kinds = ", ".join("%s %s" % (s.get("Type"), s.get("Type Detail")) for s in sticks)
    if any(unknown(s.get("Type")) or unknown(s.get("Type Detail")) for s in sticks):
        add(NOT_EVALUATED, "RAM", "RAM type could not be read: " + kinds, "Read it on the RAM stickers.")
    else:
        good = all(s["Type"] == "DDR5" and "Registered" in s["Type Detail"].split() for s in sticks)
        add(PASS if good else FAIL, "RAM", "Type: " + kinds,
            "" if good else "This motherboard needs DDR5 Registered (RDIMM) memory.")
    ecc = re.search(r"Error Correction Type: (.+)", out)
    if not ecc or unknown(ecc.group(1)):
        add(NOT_EVALUATED, "RAM", "Error correction (ECC) could not be read", "Look for ECC in the BIOS.")
    else:
        good = "ECC" in ecc.group(1)
        add(PASS if good else FAIL, "RAM", "Error correction: " + ecc.group(1),
            "" if good else "Turn on ECC in BIOS, or the sticks are not ECC.")

    rated = [number(s.get("Speed")) for s in sticks]
    if None in rated:
        add(NOT_EVALUATED, "RAM", "Rated RAM speed could not be read", "Read the speed on the RAM stickers.")
    else:
        good = min(rated) >= 5600
        add(PASS if good else FAIL, "RAM", "Rated speed %d MT/s (expected 5600)" % min(rated),
            "" if good else "Wrong RAM sticks.")
    running = [number(s.get("Configured Memory Speed", s.get("Configured Clock Speed"))) for s in sticks]
    if None in running:
        add(NOT_EVALUATED, "RAM setup", "The speed the RAM runs at could not be read", "Look for it in the BIOS.")
    else:
        good = min(running) >= 5600
        add(PASS if good else WARN, "RAM setup", "RAM is running at %d MT/s" % min(running),
            "" if good else "Set the memory speed to 5600 in BIOS.")

    banks = [s.get("Bank Locator") for s in sticks]
    if len(sticks) > 1 and len(set(banks)) < len(banks):
        add(WARN, "RAM setup", "Could not confirm that each stick is on its own memory channel",
            "Ask the seller to show which slots GIGABYTE recommends for 2 sticks.")
    makers = sorted({s.get("Manufacturer", "not reported").strip() for s in sticks})
    if not all("vcolor" in re.sub("[^a-z]", "", m.lower()) for m in makers):
        ask("RAM", "The sticks report this maker: %s. Do both RAM stickers say V-Color, 64GB, DDR5-5600, RDIMM?"
            % ", ".join(makers), "Ask the seller to show the RAM stickers with the PC switched off.")
    check_ram_model(sorted({s.get("Part Number", "").strip() for s in sticks}))


def check_ram_model(inside):
    """Compare the part number stored in the sticks with the quotation."""
    def plain(text):
        return re.sub("[^0-9A-Z]", "", text.upper())
    ordered, key = order_text("RAM MODEL", "Type the RAM part number (P/N) from your QUOTATION.")
    names = " and ".join(x or "not reported" for x in inside)
    if not ordered:
        add(NOT_EVALUATED, "RAM", "RAM part number is %s, but the one on your quotation is not known" % names,
            "Write it in serials.txt after RAM MODEL, or ask the seller for it.", keys=(key,))
    elif any(unknown(x) for x in inside):
        ask("RAM", "Do both RAM stickers show part number %s?" % ordered,
            "Ask the seller to show the RAM stickers with the PC switched off.", keys=(key,))
    elif all(plain(x) == plain(ordered) for x in inside):
        add(PASS, "RAM", "RAM part number is %s, the same as your quotation" % names, keys=(key,))
    elif all(plain(ordered) in plain(x) or plain(x) in plain(ordered) for x in inside):
        add(NOT_EVALUATED, "RAM", "RAM part number is %s, your quotation shows only a part of it: %s" % (names, ordered),
            "Get the full part number from the seller.", keys=(key,))
    else:
        add(FAIL, "RAM", "RAM part number is %s, but your quotation says %s" % (names, ordered),
            "Ask the seller to explain. A kit of 2 sticks can have its own number: get that in writing.", keys=(key,))


def nvme_drives():
    return sorted(glob.glob(SYS + "/class/nvme/nvme*"))


def ordered_ssd():
    """The folder of the first Samsung 9100 PRO, or None."""
    return next((d for d in nvme_drives() if "9100 PRO" in read(d + "/model")), None)


def drive_tb(block_name):
    return (number(read("%s/block/%s/size" % (SYS, block_name))) or 0) * 512 / 1e12


def check_ssd():
    d = ordered_ssd()
    check_other_drives(d)
    if not d:
        add(FAIL, "SSD", "No Samsung 9100 PRO found. Found: %s" % (
            [read(x + "/model") for x in nvme_drives()] or "no NVMe drive"),
            "You ordered a Samsung 9100 PRO 2TB.")
        return
    tb = drive_tb(os.path.basename(d) + "n1")
    if not tb:
        add(NOT_EVALUATED, "SSD", "%s: the size could not be read" % read(d + "/model"), "Run: lsblk -d -o MODEL,SIZE")
    else:
        good = 1.9 < tb < 2.1
        add(PASS if good else FAIL, "SSD", "%s, %.2f TB" % (read(d + "/model"), tb),
            "" if good else "You ordered the 2TB size.")
    speed, width = number(read(d + "/device/current_link_speed")), number(read(d + "/device/current_link_width"))
    if speed is None or width is None:
        add(NOT_EVALUATED, "SSD link", "SSD link speed could not be read", "Try a newer Ubuntu version.")
    else:
        good = speed >= 32 and width == 4
        add(PASS if good else FAIL, "SSD link", "SSD link %g GT/s x%d (expected 32 GT/s x4 = PCIe Gen5)" % (speed, width),
            "" if good else "Move the SSD to an M.2 slot on the motherboard and set it to Gen5/Auto in BIOS.")


def check_other_drives(main):
    """You ordered one SSD. Any other drive inside may be used, or belong to somebody else."""
    extra = []
    for d in nvme_drives():
        if d != main:
            use = ssd_usage(os.path.basename(d))
            extra.append("%s, %.2f TB, serial %s%s" % (
                read(d + "/model") or "no name", drive_tb(os.path.basename(d) + "n1"), read(d + "/serial") or "not readable",
                ", was on for %d hours" % use["hours"] if use else ""))
    for d in sorted(glob.glob(SYS + "/block/sd*")):
        text = "%s (%s), %.2f TB" % (read(d + "/device/model") or "no name", os.path.basename(d), drive_tb(os.path.basename(d)))
        if "/usb" in os.path.realpath(d):
            info("USB drive, not counted: " + text)
        else:
            extra.append(text)
    for text in extra:
        add(WARN, "Other drives", "Extra drive inside: " + text,
            "You ordered one SSD. Ask the seller why this drive is inside.")
    if not extra:
        add(PASS, "Other drives", "No other drive inside")


# ---------------------------------------------------------------- Heat test

def cpu_temp():
    for h in glob.glob(SYS + "/class/hwmon/hwmon*"):
        if read(h + "/name") == "k10temp":
            t = number(read(h + "/temp1_input"))
            return t / 1000 if t else None
    return None


def burn_cpu():
    signal.signal(signal.SIGINT, signal.SIG_IGN)   # Ctrl-C is handled by the main program
    data = b"x" * 1000000
    while True:
        hashlib.sha512(data).digest()


def heat_test(minutes):
    """Run the heat test, or use the last one if it was long enough and nothing in it is bad or open."""
    rows = [Result(*row) for row in heat.get("rows", ())]
    usable = rows and heat["minutes"] >= minutes and all(
        r.status in (PASS, WARN) or r.status == NOT_EVALUATED and (r.area, r.text) in accepted for r in rows)
    notes = [r for r in rows if r.status != PASS]
    if usable and notes:
        say("  The heat test from %s has a note: %s" % (heat["when"], notes[0].text))
        try:
            reply = input("  ? Repeat the heat test? y = yes (choose y after a repair), Enter = no: ")
        except EOFError:
            reply = ""
        usable = reply.strip().lower() not in ("y", "yes")
    if usable:
        say("  Using the heat test from %s. It is not repeated." % heat["when"])
        for r in rows:
            add(*r)
        check_log()
        return
    heat.clear()
    run_heat_test(minutes)
    check_log()
    if minutes > 0:
        heat.update(minutes=minutes, when=time.strftime("%Y-%m-%d %H:%M"),
                    rows=[list(r) for r in now["results"]])


def run_heat_test(minutes):
    if minutes <= 0:
        add(NOT_EVALUATED, "Cooling", "Heat test was skipped", "Run again without --minutes 0.")
        return
    has_gpu = smi("name") is not None
    say("  All CPU cores will work hard for %g minutes. The fans will get louder." % minutes)
    say("  Ask the seller to start a GPU stress program (for example FurMark) NOW, and keep it running.")
    try:
        input("  Press Enter when it is running (or if there is none): ")
    except EOFError:
        pass

    workers = [multiprocessing.Process(target=burn_cpu, daemon=True) for _ in range(os.cpu_count() or 1)]
    cpu, gpu_c, gpu_w, gen, reasons = [], [], [], [], {}
    for w in workers:
        w.start()
    try:
        end, next_print = time.monotonic() + minutes * 60, 0   # not the clock: it can jump
        while time.monotonic() < end:
            time.sleep(SAMPLE_SECONDS)
            cpu.append(cpu_temp() or 0)
            if has_gpu:
                gpu_c.append(number(smi("temperature.gpu")) or 0)
                gpu_w.append(number(smi("power.draw", "power.draw.instant")) or 0)
                gen.append(number(smi("pcie.link.gen.gpucurrent", "pcie.link.gen.current")) or 0)
                for why in ("hw_thermal_slowdown", "hw_power_brake_slowdown", "sw_thermal_slowdown"):
                    reasons.setdefault(why, set()).add(
                        smi("clocks_event_reasons." + why, "clocks_throttle_reasons." + why))
            if time.monotonic() >= next_print:
                next_print = time.monotonic() + 30
                print("    %3d s left | CPU %d C%s" % (max(0, end - time.monotonic()), cpu[-1],
                      " | GPU %d C, %d W" % (gpu_c[-1], gpu_w[-1]) if has_gpu else ""), flush=True)
    finally:
        for w in workers:
            w.terminate()

    top = max(cpu, default=0)
    if not top:
        add(NOT_EVALUATED, "Cooling", "CPU temperature could not be read", "Use a newer Ubuntu version.")
    elif top >= CPU_MAX_C:
        add(FAIL, "Cooling", "CPU reached %d C (limit %d C)" % (top, CPU_MAX_C),
            "Seller must check the cooler: pump connected, fans on, plastic film removed, thermal paste.")
    elif top >= CPU_MAX_C - 5:
        add(WARN, "Cooling", "CPU reached %d C, close to the %d C limit" % (top, CPU_MAX_C),
            "Ask the seller to check the pump, the fans and the thermal paste.")
    else:
        add(PASS, "Cooling", "CPU stayed at or below %d C for %g minutes (limit %d C)" % (top, minutes, CPU_MAX_C))

    if minutes < FULL_HEAT_MINUTES:
        add(WARN, "Cooling", "Short heat test: %g minutes instead of %d" % (minutes, FULL_HEAT_MINUTES),
            "Run this again without --minutes.")

    watts = max(gpu_w, default=0)
    full = 100 * sum(w >= GPU_FULL_WATTS for w in gpu_w) // max(1, len(gpu_w))     # % of the test
    if "Active" in reasons.get("hw_thermal_slowdown", ()) or "Active" in reasons.get("hw_power_brake_slowdown", ()):
        add(FAIL, "GPU load", "GPU slowed itself down because of heat or a power problem",
            "Seller must check the GPU power cable, the PSU and the case airflow.")
    elif watts < GPU_FULL_WATTS:
        add(NOT_EVALUATED, "GPU load", "GPU was not under full load (highest %d W of 600 W)" % watts,
            "Run this again while a GPU stress program is running.")
    elif full < 80:
        add(NOT_EVALUATED, "GPU load", "GPU was under full load for only %d%% of the test" % full,
            "The stress program stopped or started late. Start it first, and keep it running.")
    elif None in set().union(*reasons.values()):
        add(NOT_EVALUATED, "GPU load", "The driver does not say if the GPU slowed down", "Update the NVIDIA driver.")
    else:
        if "Active" in reasons["sw_thermal_slowdown"]:
            add(WARN, "GPU load", "GPU ran at up to %d W, but it lowered its speed to stay cool (%d C)" % (watts, max(gpu_c)),
                "Ask the seller to check the case fans and the space around the GPU.")
        else:
            add(PASS, "GPU load", "GPU ran at up to %d W and %d C without slowing down" % (watts, max(gpu_c)))
        add(PASS if max(gen) >= 5 else FAIL, "PCIe", "PCIe Gen%d under load (expected Gen5)" % max(gen),
            "" if max(gen) >= 5 else "Set the GPU slot to Gen5/Auto in BIOS and reseat the card.")


def check_log():
    log = run("dmesg")
    if log is None:
        add(NOT_EVALUATED, "Stability", "System error log could not be read", "Run with sudo.")
    else:
        bad = [l for l in log.splitlines() if re.search(r"\[Hardware Error\]|NVRM: Xid|AER: .*(Uncorrect|Fatal)", l)]
        for line in bad[:5]:
            info(line)
        add(FAIL if bad else PASS, "Stability", "%d hardware errors in the system log" % len(bad),
            "Show these lines to the seller." if bad else "")


# ---------------------------------------------------------------- Serial numbers

def without_label(text):
    """The number alone, if the user also copied 'S/N:'."""
    return re.sub(r"^\s*(S/N\s*[:#]?|SN\s*[:#]|SERIAL[^:]*:)", "", text.upper()).strip()


def clean_serial(text):
    """Ignore 'S/N:', spaces and dashes, and treat the letters O and I as 0 and 1."""
    return re.sub("[^0-9A-Z]", "", without_label(text)).replace("O", "0").replace("I", "1")


def load_serials(path):
    """Read 'PART = serial number' lines into serial_list. Returns a list of problems."""
    try:
        with open(path, encoding="utf-8-sig", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError as e:
        return ["Cannot open %s: %s" % (path, e.strerror)]
    problems, seen = [], set()
    for n, line in enumerate(lines, 1):
        full, line = line, re.sub(r"(^|\s)#.*", "", line).strip()
        if not line:
            continue
        part, _, number = re.sub(r"[=:]", "=", line, count=1).partition("=")
        part = re.sub(r"^RAM\s*([12])$", r"RAM \1", " ".join(part.upper().split()))
        if part in ORDER_TEXTS:     # a model name can contain #
            number = re.sub(r"[=:]", "=", full, count=1).partition("=")[2]
        if part not in LIST_NAMES:
            problems.append("Line %d: '%s' is not a part name. Use: %s" % (n, part, ", ".join(LIST_NAMES)))
        elif part in seen:
            problems.append("Line %d: %s is in the list twice" % (n, part))
        elif part in WARRANTY_NAMES:
            value = warranty_value(number)
            if value is None:
                problems.append("Line %d: write the warranty end date like 2029-12-31, "
                                "or write VALID, EXPIRED or NOT FOUND" % n)
            elif value:
                serial_list[part] = value
        elif number.strip() and part not in ORDER_TEXTS and not clean_serial(number):
            problems.append("Line %d: '%s' is not a serial number" % (n, number.strip()))
        elif part in DATE_CODES and number.strip() and not made_on(number.strip()):
            problems.append("Line %d: write the year and week as 4 digits, for example 2541" % n)
        elif number.strip():
            serial_list[part] = number.strip()
        seen.add(part)
    return problems


SERIAL_HELP = ("First look for a second S/N on the box: some brands print their own number too. "
               "If none matches, ask the seller to explain before you pay.")
NO_STICKER = "If the part has no number you can see, you can accept it unchecked at the end."


def area_of(part):
    """RAM 1 -> RAM, MOTHERBOARD -> Motherboard: the name used on the result screen."""
    names = {name.upper(): name for name, *_ in PARTS}
    return names[part.split()[0]]


def readable(serial):
    """False for the filler texts that some parts report instead of a serial number."""
    text = re.sub("[^0-9A-Z]", "", (serial or "").upper())
    return len(text) >= 4 and bool(text.strip("0")) and bool(text.strip("F")) and not re.match(
        "NONE|UNKNOWN|NOTSPEC|NOTAVAIL|NOTSUPP|NOTAPPL|INSUFF|DEFAULT|TOBEFILLED|SYSTEMSERIAL|SERIALNUM|0?123456789", text)


def match_serial(part, box, real):
    """PASS, FAIL, or NOT_EVALUATED if one number is only a piece of the other."""
    got, wanted = clean_serial(box), clean_serial(real)
    if part == "MOTHERBOARD":   # the label starts with SN, the board may leave it out
        got, wanted = re.sub("^SN", "", got), re.sub("^SN", "", wanted)
    if part == "UPS":           # some lists and barcodes put one more S before an APC number
        got, wanted = (re.sub(r"^S(?=[0-9A-Z]{2}\d{4})", "", x) for x in (got, wanted))
    if part.startswith("RAM") and re.match(r"\d{9,10}$", got) and re.match("[0-9A-F]{8}$", wanted):
        got = "%08X" % int(got)     # the label can show the stored number in decimal
    # Owners report that Samsung boxes leave out the last character.
    if got == wanted or (part == "SSD" and len(got) == 14 and wanted[:-1] == got):
        return PASS
    return NOT_EVALUATED if got and (got in wanted or wanted in got) else FAIL


def box_key(part):
    return "S/N on the %s box" % part


def box_number(part):
    """The number on the box: from the user's list, or typed now."""
    return text_for(box_key(part), part, "Type the serial number (S/N) printed on the %s BOX." % part, "cannot check")


def serial_result(part, status, text, todo="", inside="", how=MEASURED, keys=(), quiet=False):
    now["serials"].append((part, answers.get(box_key(part)) or serial_list.get(part) or "-", inside, status, text))
    add(status, area_of(part) + " serial", text, todo, how, tuple(keys) or (box_key(part),), quiet)


def compare_serial(part, real):
    """Compare the serial stored inside the part with the one from its box."""
    tries = 0 if box_key(part) in answers else 2
    box = box_number(part)
    if not readable(real):
        info("The %s serial number could not be read by software" % part)
        check_sticker(part)
        return
    while box and tries and match_serial(part, box, real) != PASS:
        say("    %s: %s is not the same. Look at the box again (%d left)." % (part, box, tries))
        again = type_text("Type every character of the S/N on the %s BOX." % part, "it is really like this")
        if not again:
            break
        box, tries = again, tries - 1
        answers[box_key(part)] = box
    if not box:
        serial_result(part, NOT_EVALUATED, "%s serial is %s, but the number on the box is not known" % (part, real),
                      "Ask the seller for the %s box and compare this number." % part, real)
        return
    status = match_serial(part, box, real)
    text, todo = {
        PASS: ("%s serial MATCHES: %s" % (part, real), ""),
        FAIL: ("%s serial does NOT MATCH: inside %s, box or list %s" % (part, real, box), SERIAL_HELP),
        NOT_EVALUATED: ("%s serial matches only in part: inside %s, box or list %s" % (part, real, box),
                        "Type every character from the box. If the box really shows less, compare the sticker on the part."),
    }[status]
    if status == PASS and clean_serial(box) != clean_serial(real):
        text += " (the box leaves out the last character)"
    serial_result(part, status, text, todo, real)


def check_sticker(part, inside="", yes=PASS):
    """Software cannot compare this number, so the user compares the sticker with the box."""
    box = box_number(part)
    if not box:
        serial_result(part, NOT_EVALUATED, "%s serial: the number on the box is not known" % part,
                      "Write the S/N from the box in serials.txt, then compare it with the sticker on the part. "
                      + NO_STICKER, "not checked", LOOKED)
        return
    question = "Does the sticker on the %s itself show serial number %s?" % (part, box)
    if inside:
        question = "The stick reports %s, which is another style of number. %s" % (inside, question)
    reply, keys = yes_no(question), [question, box_key(part)]
    status, sticker = {"y": yes, "n": FAIL}.get(reply, NOT_EVALUATED), ""
    text = "%s -> %s" % (question, {"y": "yes", "n": "NO"}.get(reply, "not checked"))
    if reply == "n":
        keys.append("S/N on the %s sticker" % part)
        sticker = text_for(keys[-1], "", "Type the number that is on the %s itself." % part, "there is none, or I cannot read it")
        if sticker and match_serial(part, box, sticker) == PASS:
            status, text = PASS, "%s serial MATCHES: %s" % (part, sticker)
        else:
            text = "%s serial does NOT MATCH: on the part %s, box or list %s" % (part, sticker or "another number", box)
    say("    " + paint(status) + " " + (text if reply == "n" else "your answer: %s" % ("yes" if reply == "y" else "not checked")))
    todo = {PASS: "", FAIL: SERIAL_HELP, WARN: "Keep a photo of the sticker, and ask the seller why the numbers are different.",
            NOT_EVALUATED: "Look at the sticker with the PC switched off, or at a photo of it. " + NO_STICKER}[status]
    serial_result(part, status, text, todo, "not checked" if status == NOT_EVALUATED else
                  sticker or ("other: " + inside if inside else "checked by eye"), LOOKED, keys, quiet=True)


def check_ram_serials(inside):
    """Match two box numbers with two sticks. One stick can only match one number."""
    left = [x for x in inside if readable(x)]
    hidden = len(inside) - len(left)    # sticks that do not tell their number
    parts = ("RAM 1", "RAM 2")
    boxes = {part: box_number(part) for part in parts}
    same = bool(boxes["RAM 1"]) and clean_serial(boxes["RAM 1"]) == clean_serial(boxes["RAM 2"])
    if same:
        parts = ("RAM 1",)
    pairs = {}
    for wanted in (PASS, NOT_EVALUATED, FAIL):      # the best pairs first
        for part in parts:
            stick = next((x for x in left if boxes[part] and match_serial(part, boxes[part], x) == wanted), None)
            # A number that fits no stick can still belong to a stick that hides its number.
            open_boxes = [p for p in parts if boxes[p] and p not in pairs]
            if part not in pairs and stick and (wanted != FAIL or len(open_boxes) > hidden):
                pairs[part] = (wanted, stick)
                left.remove(stick)
    for part in parts:
        status, stick = pairs.get(part, (None, ""))
        if status == PASS:
            other = "" if clean_serial(boxes[part]) == clean_serial(stick) else " (the same number as %s)" % boxes[part]
            serial_result(part, PASS, "%s serial MATCHES: %s%s" % (part, stick, other), "", stick)
        elif status == NOT_EVALUATED:
            serial_result(part, NOT_EVALUATED, "%s serial matches only in part: inside %s, box or list %s" % (part, stick, boxes[part]),
                          "Type every character from the box.", stick)
        elif status == FAIL and (len(clean_serial(stick)) == len(clean_serial(boxes[part])) or
                                 any(s == PASS for s, _ in pairs.values())):    # the other stick shows that the style is the same
            serial_result(part, FAIL, "%s serial does NOT MATCH: inside %s, box or list %s" % (part, stick, boxes[part]), SERIAL_HELP, stick)
        elif status == FAIL:
            check_sticker(part, stick, yes=WARN)
        elif hidden or not inside or not boxes[part]:
            check_sticker(part)
        else:
            serial_result(part, FAIL, "%s serial %s: there is no second stick" % (part, boxes[part]),
                          "Ask the seller to show both sticks.", "no stick")
    if same:
        serial_result("RAM 2", NOT_EVALUATED, "The same number %s is written for both RAM sticks, so one stick is not checked"
                      % boxes["RAM 2"], "Write the S/N of each stick. Only one S/N for the kit? Accept this point at the end.",
                      left[0] if left else "not checked")


def check_serials():
    say("  Some numbers are on stickers inside the PC. Use photos taken before the parts went in.")
    say("  No photo? Press Enter now. You can switch off, look, and answer it in the next run.")
    gpu, ssd = smi("serial"), ordered_ssd()
    compare_serial("GPU", gpu)
    shown = gpu if readable(gpu) else answers[box_key("GPU")]
    if shown:
        ask("Invoice", "Does the invoice or warranty card also show GPU serial %s?" % shown,
            "Ask the seller to write this number on the invoice. You may need it for the warranty.")
    compare_serial("SSD", read(ssd + "/serial") if ssd else "")
    compare_serial("MOTHERBOARD", read(SYS + "/class/dmi/id/board_serial"))
    made_info("MOTHERBOARD")    # in this step, so a corrected number also corrects the date
    check_ram_serials([s.get("Serial Number", "") for s in ram_sticks(run("dmidecode", "-t", "memory") or "")])
    for part in ("PSU", "COOLER", "CASE", "CPU"):
        check_sticker(part)


# ---------------------------------------------------------------- New or used

def nvme_log(name, page, size):
    """Read one of the logs an SSD keeps about itself (NVMe "Get Log Page"). It only reads. Needs root."""
    try:
        import fcntl
        log = ctypes.create_string_buffer(size)
        cmd = bytearray(struct.pack("=BBHIIIQQ10I", 2, 0, 0, 0xFFFFFFFF, 0, 0, 0, ctypes.addressof(log),
                                    0, size, ((size // 4 - 1) << 16) | page, 0, 0, 0, 0, 0, 0, 0))
        with open(DEV + "/" + name, "rb", buffering=0) as f:
            if fcntl.ioctl(f, 0xC0484E41, cmd) == 0:
                return log.raw
    except (ImportError, OSError):
        pass
    return None


def ssd_usage(name):
    """The counters the SSD keeps about itself, as a dict, or None."""
    raw = nvme_log(name, 2, 512)
    if raw:
        return parse_health_log(raw)
    try:
        log = json.loads(run("smartctl", "-j", "-A", "/dev/" + name) or "")["nvme_smart_health_information_log"]
        return {"hours": log["power_on_hours"], "starts": log["power_cycles"],
                "tb": log["data_units_written"] * 512000 / 1e12, "read": log["data_units_read"] * 512000 / 1e12,
                "worn": log["percentage_used"], "cuts": log["unsafe_shutdowns"], "faults": log["media_errors"]}
    except (ValueError, KeyError, TypeError):
        return None


def parse_health_log(raw):
    def big(offset):
        return int.from_bytes(raw[offset:offset + 16], "little")
    return {"hours": big(128), "starts": big(112), "tb": big(48) * 512000 / 1e12, "read": big(32) * 512000 / 1e12,
            "worn": raw[5], "cuts": big(144), "faults": big(160)}


def ssd_tests(name):
    """The hour of each self-test that the SSD remembers. None if this SSD does not keep that log."""
    raw = nvme_log(name, 6, 564)
    return parse_test_log(raw) if raw else None


def parse_test_log(raw):
    tests = [raw[n:n + 28] for n in range(4, 564, 28)]
    return [int.from_bytes(t[4:12], "little") for t in tests if t[0] & 15 != 15]    # 15 = empty place


def gpu_rows():
    """Repaired memory rows: (after small errors, after big errors, a repair failed), or None."""
    out = run("nvidia-smi", "-i", "0", "--query-remapped-rows=remapped_rows.correctable,"
              "remapped_rows.uncorrectable,remapped_rows.failure", "--format=csv,noheader,nounits")
    m = re.match(r"\s*(\d+)\s*,\s*(\d+)\s*,\s*(yes|no|[01])\s*$", (out or "").split("\n")[0], re.I)
    return (int(m.group(1)), int(m.group(2)), m.group(3).lower() in ("yes", "1")) if m else None


def read_bytes(path):
    try:
        with open(path, "rb") as f:
            return f.read()
    except OSError:
        return b""


def start_list():
    """What the motherboard remembers to start from: (name, ID of the disk partition or nothing). None if not readable."""
    files = glob.glob(SYS + "/firmware/efi/efivars/Boot" + "[0-9A-F]" * 4 + "-*")
    entries = [parse_start_entry(read_bytes(path)[4:]) for path in sorted(files)]   # the first 4 bytes are flags
    return entries or None


def parse_start_entry(raw):
    """One UEFI load option: flags, length of the path, name, and the path to the program."""
    end = 6
    while raw[end:end + 2] not in (b"\0\0", b""):
        end += 2
    name = "".join(c if " " <= c <= "~" else "?" for c in raw[6:end].decode("utf-16-le", "replace"))
    path, disk = raw[end + 2:end + 2 + int.from_bytes(raw[4:6], "little")], ""
    while len(path) >= 4:
        size = int.from_bytes(path[2:4], "little")
        if size < 4:
            break
        if path[:2] == b"\4\1" and size >= 42 and len(path) >= 42:     # a hard drive
            if path[41] == 2:
                disk = str(uuid.UUID(bytes_le=path[24:40]))
            elif path[41] == 1:
                disk = "%08x-%02x" % struct.unpack("<II", path[24:28] + path[4:8])
        path = path[size:]
    return name, disk


def partitions_here():
    """The IDs of all disk partitions in this PC now, or None."""
    try:
        return {x.lower() for x in os.listdir(DEV + "/disk/by-partuuid")}
    except OSError:
        return None


def tpm_answer():
    """Ask the security chip (TPM) for its clock. This only reads. Needs root."""
    for name in ("tpmrm0", "tpm0"):
        try:
            f = os.open("%s/%s" % (DEV, name), os.O_RDWR)
        except OSError:
            continue
        try:
            os.write(f, struct.pack(">HII", 0x8001, 10, 0x181))     # TPM2_ReadClock
            return os.read(f, 4096)
        except OSError:
            pass
        finally:
            os.close(f)
    return b""


def tpm_clock():
    """(hours with power, number of starts) since the TPM was last cleared, or None."""
    raw = tpm_answer()
    if len(raw) < 35 or raw[6:10] != b"\0\0\0\0":
        return None
    clock, starts = struct.unpack(">QI", raw[18:30])
    return clock / 3600000, starts


def ram_dates():
    """The date each DDR5 stick was made, from its own memory. Only the dates that can be read."""
    dates = []
    for path in sorted(glob.glob(SYS + "/bus/i2c/drivers/spd5118/*/eeprom")):
        raw = read_bytes(path)
        if len(raw) > 516 and raw[2] == 0x12:   # DDR5
            dates.append(made_on("%02x%02x" % (raw[515], raw[516])))
    return [d for d in dates if d]


def made_on(code):
    """2620 -> the Monday of week 20 of 2026. None if it is not a week, or in the future."""
    try:
        date = datetime.datetime.strptime("20%s %s 1" % re.match(r"(\d\d)(\d\d)$", code).groups(), "%G %V %u").date()
    except (AttributeError, ValueError):
        return None
    return date if date <= datetime.date.today() else None


def made_date(part, serial):
    """GIGABYTE and APC serials contain the year and week of production, for example 2620."""
    m = re.match({"UPS": r"S?[0-9A-Z]{2}(\d{4})", "MOTHERBOARD": r"(?:SN|(?=\d{10,12}$))(\d{4})"}[part],
                 re.sub(r"\s", "", without_label(serial)))
    return made_on(m.group(1)) if m else None


def week_name(date):
    return "week %d of %d" % (date.isocalendar()[1], date.isocalendar()[0])


def days_old(date):
    return (datetime.date.today() - date).days


def add_sign(key, status, found_text, text="", todo="", how=MEASURED, keys=(), quiet=False):
    """Record one sign of use. It counts for the answer to "New?" of its part."""
    sign = SIGNS[key]
    text = text or "%s, %s: %s" % (sign.part, sign.name[0].lower() + sign.name[1:], found_text)
    now["signs"].append((key, found_text, status, text))
    add(status, sign.part + " new", text, "" if status == PASS else todo, how, keys, quiet)


def look_question(key):
    return "%s, %s: do you see NEW or USED?" % (SIGNS[key].part, SIGNS[key].name[0].lower() + SIGNS[key].name[1:])


def guided_look(key, used=FAIL):
    """Say where to look, and what new and used look like. The user chooses."""
    sign, question = SIGNS[key], look_question(key)
    if question not in answers:
        say("\n  %s" % sign.part.upper())
        for label, text in (("Look", sign.check), ("NEW", sign.fresh), ("USED", sign.used)):
            say(textwrap.fill(text, WIDTH + 2, initial_indent="    %-7s" % label, subsequent_indent=" " * 11))
    reply = choose(question, "n = new, u = used, ? = not sure",
                   {"n": "n", "new": "n", "u": "u", "used": "u", "?": "?", "not sure": "?"})
    status = {"n": PASS, "u": used, "?": WARN}.get(reply, NOT_EVALUATED)
    todo = {FAIL: "If it was used before, ask the seller for a new one.",
            WARN: "Ask the seller to look at it with you and to explain. You can answer again.",
            NOT_EVALUATED: "Look at it with the seller, or at a photo from the build. Nobody can show it? Accept this point at the end."}
    add_sign(key, status, "you chose: " + {"n": "new", "u": "used", "?": "not sure"}.get(reply, "nothing yet"),
             todo=todo.get(status, ""), how=LOOKED, keys=(question,))


def best_serial(part):
    """The number inside the part, or the one from the box if it is longer or the only one. Can be empty."""
    for name, box_text, inside, *_ in found("serials"):
        if name == part:
            known = [without_label(x) for x in (inside, box_text) if x != "-"]
            # A text with a space, like 'checked by eye', is not a number from the part.
            return max([x for x in known if " " not in x] or known[1:] or [""], key=lambda x: len(clean_serial(x)))
    return ""


def made_info(part):
    key = {"MOTHERBOARD": "mb_made", "UPS": "ups_made"}[part]
    made = made_date(part, best_serial(part))
    if not made:
        serial = best_serial(part)
        add_sign(key, NOT_EVALUATED, "not known", "%s: its serial number %s" % (
            part, "does not tell when it was made" if serial else "is not known, so its date is not known"),
            "Look for a date on the box or on the part." if serial else "Type the serial number.", LOOKED, () if serial else (box_key(part),))
        return
    old = days_old(made) > OLD_STOCK_DAYS
    measured = part == "MOTHERBOARD" and readable(read(SYS + "/class/dmi/id/board_serial"))
    add_sign(key, WARN if old else PASS, week_name(made),
             "%s was made in the week of %s, %d days ago (from its serial number)" % (part, made, days_old(made)),
             "It is old for a new part. Ask the seller if it was used or returned, and get an invoice with today's date.",
             MEASURED if measured else LOOKED, (box_key(part),))


def limit(value, new, used):
    return FAIL if value > used else WARN if value > new else PASS


def check_ssd_use():
    ssd = ordered_ssd()
    name = os.path.basename(ssd) if ssd else ""
    use = ssd_usage(name) if ssd else None
    if use is None:
        for key in ("ssd_hours", "ssd_data", "ssd_fit", "ssd_faults"):
            add_sign(key, NOT_EVALUATED, "not readable", "The counters of the SSD could not be read",
                     "Run: sudo apt install smartmontools, then run this again.")
        return
    ask_why = "This is more than a normal setup. Ask the seller why."
    replace = "This SSD was used before. Ask the seller for a new one."
    status = limit(use["hours"], NEW_HOURS, USED_HOURS)
    add_sign("ssd_hours", status, "{:,} hours".format(use["hours"]),
             "SSD was on for %.1f days (%d hours)" % (use["hours"] / 24, use["hours"]), replace if status == FAIL else ask_why)
    status = worst([limit(use["tb"], NEW_TB, USED_TB), limit(use["read"], NEW_TB, USED_TB), limit(use["worn"], 0, 1)])
    add_sign("ssd_data", status, "%.2f TB and %.2f TB, %d%% worn" % (use["tb"], use["read"], use["worn"]),
             "SSD: %.2f TB written, %.2f TB read, %d%% worn" % (use["tb"], use["read"], use["worn"]),
             replace if status == FAIL else ask_why)

    tests = ssd_tests(name)
    log = "it keeps no test log" if tests is None else "its test log is empty" if not tests else \
        "its last test was at %d hours" % max(tests)
    fact = "%d starts in %d hours, %s" % (use["starts"], use["hours"], log)
    if tests and max(tests) > use["hours"]:
        add_sign("ssd_fit", FAIL, fact, "SSD: a test was made at %d hours, but the counter says only %d hours" % (max(tests), use["hours"]),
                 "Somebody set the counter back. Do not accept this SSD.")
    elif use["starts"] == 0 or use["starts"] > max(50, use["hours"]) or use["cuts"] > use["starts"]:
        add_sign("ssd_fit", WARN, fact, "SSD: the counters do not fit together: %d starts, %d hours, %d power cuts" % (
            use["starts"], use["hours"], use["cuts"]), "The counters may be wrong or set back. Ask the seller, and check the warranty start.")
    else:
        add_sign("ssd_fit", PASS, fact)
    add_sign("ssd_faults", WARN if use["faults"] or use["cuts"] > 20 else PASS,
             "%d faults, %d power cuts" % (use["faults"], use["cuts"]), "",
             "A new SSD should have 0 faults and few power cuts. Ask the seller why.")
    now["proofs"].append(("SSD hours", "sudo smartctl -A /dev/" + name, "Power On Hours: {:,} (or a little more: it keeps counting)".format(use["hours"])))


def check_gpu_history():
    rows, errors = gpu_rows(), number(smi("ecc.errors.uncorrected.aggregate.total"))
    fixed = number(smi("ecc.errors.corrected.aggregate.total"))
    both = "The driver does not report the memory history of the GPU"
    todo = "Update the NVIDIA driver. Some cards never report it: then accept this point at the end, and get the GPU warranty in writing."
    if rows is None:
        add_sign("gpu_rows", NOT_EVALUATED, "not reported", both if errors is None else
                 "The driver does not report if GPU memory was repaired", todo)
    else:
        small, big, failed = rows
        add_sign("gpu_rows", FAIL if failed else WARN if small or big else PASS, "%d" % (small + big),
                 "GPU: %d repaired memory rows%s" % (small + big, ", and a repair FAILED" if failed else ""),
                 "NVIDIA says a card with a failed repair can be returned. Do not accept it." if failed else
                 "A new card should have 0. The repairs stay for the life of the card. Ask the seller to explain.")
        now["proofs"].append(("GPU repairs", "nvidia-smi -q -d ROW_REMAPPER",
                              "Correctable Error: %d, Uncorrectable Error: %d" % (small, big)))
    if errors is None:
        add_sign("gpu_errors", NOT_EVALUATED, "not reported", both if rows is None else
                 "The driver does not report the memory errors of the GPU", todo)
    else:
        text = "%d, and %s corrected" % (errors, "an unknown number" if fixed is None else "%d" % fixed)
        add_sign("gpu_errors", WARN if errors or (fixed or 0) > 100 else PASS, text, "GPU memory errors since it was made: " + text,
                 "A new card should have 0. Ask the seller to explain.")


def check_start_list():
    entries, here = start_list(), partitions_here()
    if entries is None or here is None:
        add_sign("mb_start", NOT_EVALUATED, "not readable", "The start list of the motherboard could not be read",
                 "Start Linux in UEFI mode, not in the old BIOS mode (CSM). Then run this again.")
        return
    disks = [(name, disk) for name, disk in entries if disk]
    old = [name or "no name" for name, disk in disks if disk not in here]
    add_sign("mb_start", WARN if old else PASS, ", ".join(old) or "none",
             "Motherboard remembers %d drive%s not in this PC: %s" % (len(old), " that is" if len(old) == 1 else "s that are", ", ".join(old))
             if old else "Motherboard remembers no drive from another PC",
             "Ask the seller: was it a test drive, or an earlier setup of this SSD? If not, the board was used in another PC.")
    now["proofs"].append(("Start list", "efibootmgr -v", "%d line%s with HD(" % (len(disks), "" if len(disks) == 1 else "s")))


def check_powered_on():
    clock = tpm_clock()
    if clock is None:
        add_sign("mb_time", NOT_EVALUATED, "not readable", "The powered-on time of the motherboard (TPM) could not be read",
                 "Turn on the TPM (AMD fTPM) in the BIOS, then run this again. Or accept this point at the end.")
        return
    hours, starts = clock
    add_sign("mb_time", WARN if hours > NEW_HOURS else PASS, "%d hours, %d starts" % (hours, starts),
             "Motherboard and CPU had power for %.1f days (%d hours, %d starts) since the TPM was cleared" % (hours / 24, hours, starts),
             "This is more than a normal setup. Ask the seller if the motherboard or CPU was used before.")


def check_ram_dates():
    dates, sticks = ram_dates(), len(ram_sticks(run("dmidecode", "-t", "memory") or ""))
    how, keys, unknown = MEASURED, (), not dates or len(dates) < sticks
    if unknown:
        how, keys = LOOKED, ("RAM DATE",)
        code = text_for("RAM DATE", "", "This PC cannot read the date of each RAM stick. Is a week on the stickers? "
                        "Type year and week, for example 2641.", "no date on the stickers", type_week)
        if made_on(code):
            dates, unknown = dates + [made_on(code)], False
    weeks = " and ".join(sorted({week_name(d) for d in dates}))
    if dates and (days_old(min(dates)) > OLD_STOCK_DAYS or (max(dates) - min(dates)).days > 90):
        add_sign("ram_made", WARN, weeks, "RAM was made in " + weeks,
                 "Old, or two very different dates, for new sticks. Ask the seller if they were used or returned.", how, keys)
    elif unknown:
        add_sign("ram_made", NOT_EVALUATED, weeks + ", other stick not readable" if dates else "not readable",
                 "One RAM stick was made in %s, the date of the other is not known" % weeks if dates else
                 "The date the RAM was made is not known",
                 "It needs Linux 6.11 or newer. Try: sudo modprobe spd5118, then run this again. Or accept this point at the end.", how, keys)
    else:
        add_sign("ram_made", PASS, weeks, "RAM was made in " + weeks, "", how, keys)


def type_week(question, enter_means):
    while True:
        code = type_text(question, enter_means)
        if not code or made_on(code):
            return code
        print("    Write the year and week as 4 digits, for example 2541 for week 41 of 2025.")


def check_cpu_date():
    made = made_on(text_for("CPU DATE", "CPU DATE", "CPU: type the 4 digits before the letters on its metal top, for example 2541. "
                            "The cooler hides them, so use a photo from the build.", "no photo", type_week))
    if not made:
        add_sign("cpu_date", NOT_EVALUATED, "not known", "The date code of the CPU is not known",
                 "Ask the seller for a photo of the CPU from the build. No photo? Accept this point at the end. "
                 "Do not remove the cooler for this.", LOOKED, ("CPU DATE",))
        return
    old = days_old(made) > OLD_STOCK_DAYS
    add_sign("cpu_date", WARN if old else PASS, week_name(made), "CPU was made in %s, %d days ago" % (week_name(made), days_old(made)),
             "It is old for a new part. Ask the seller if it was used or returned.", LOOKED, ("CPU DATE",))


def sign_sources():
    """Which signs of use this PC can report: (name, can it be read)."""
    ssd = ordered_ssd()
    return [("SSD counters", bool(ssd and ssd_usage(os.path.basename(ssd)))), ("GPU memory repairs", gpu_rows() is not None),
            ("GPU memory errors", smi("ecc.errors.uncorrected.aggregate.total") is not None),
            ("start list of the motherboard", start_list() is not None and partitions_here() is not None),
            ("powered-on time (TPM)", tpm_clock() is not None), ("RAM dates", bool(ram_dates()))]


def check_new():
    check_ssd_use()
    check_gpu_history()
    check_start_list()
    check_powered_on()
    check_ram_dates()
    check_cpu_date()
    say("\n  Now look at the parts. One set of marks from the seller's build is normal.")
    say("  Do not break a seal or remove a sticker: that can end the warranty. Let the")
    say("  seller take parts out, with the PC off. To do that, press Enter at these")
    say("  questions now, and answer them in the next run.")
    guided_look("gpu_box", used=WARN)
    guided_look("gpu_look")
    guided_look("cpu_box", used=WARN)
    for key in ("mb_look", "ram_look", "psu_look", "cooler_look", "case_look"):
        guided_look(key)
    ask("Promise", "Does the signed contract or invoice say that all parts are new (for example: Hang hoa moi 100%)?",
        "Ask the seller to write: all parts are new, not used and not returned.", no=WARN)


# ---------------------------------------------------------------- Warranty

def warranty_value(text):
    """A date like 2029-12-28, VALID, EXPIRED, NOT FOUND, or nothing. None if it is something else."""
    value = " ".join(text.upper().split())
    if value in ("", "VALID", "EXPIRED", "NOT FOUND"):
        return value
    try:
        if re.match(r"[0-9]{4}-[0-9]{1,2}-[0-9]{1,2}$", value):
            return datetime.datetime.strptime(value, "%Y-%m-%d").date().isoformat()
    except ValueError:
        pass
    return None


def type_warranty(question, enter_means):
    while True:
        value = warranty_value(type_text(question, enter_means))
        if value is not None:
            return value
        print("    Write the end date like 2029-12-28, or write VALID, EXPIRED or NOT FOUND.")


def days_left(value):
    """Days until the end date, or None if the answer is not a date."""
    if not value[:1].isdigit():
        return None
    return (datetime.datetime.strptime(value, "%Y-%m-%d").date() - datetime.date.today()).days


def full_days(part):
    """The usual full time in days: shortest and longest."""
    return [round(365.25 * years) for years in WARRANTY[part].years]


def usual_time(part):
    low, high = WARRANTY[part].years
    return "%d years" % high if low == high else "%d to %d years" % (low, high)


def too_late(part, value):
    left = days_left(value)
    return left is not None and left > full_days(part)[1] + LATE_DAYS


def rate_warranty(part, value):
    """Returns the status, two words for the table (ends on, started), the text, and what to do."""
    by_serial, usual = WARRANTY[part].by_serial, usual_time(part)
    if not value:
        return (NOT_EVALUATED, "-", "not checked", "was not checked",
                "Type the serial number on the official page. Then write the end date in serials.txt, or run this again and type it." if by_serial else
                "Look for the warranty time on the invoice, or ask the seller to write it there.")
    if value == "VALID":
        return PASS, "no date", "valid, no date shown", "is valid (no date shown)", ""
    if value == "NOT FOUND" and by_serial:
        return (WARN, "not found", "serial not found", "was not found by its serial number",
                "This does not prove the part is fake. Ask the seller which company handles the warranty, "
                "and get it in writing.")
    if value == "NOT FOUND":
        return (WARN, "not found", "not on the invoice", "is not on the invoice",
                "Ask the seller to write the warranty time on the invoice.")
    left = days_left(value)
    if left is None or left < 0:
        return (FAIL, value, "already over", "is already over (%s)" % value,
                "A new part must have a full warranty. Ask the seller for a different one.")
    shortest, longest = full_days(part)
    started = max(0, shortest - left)
    if too_late(part, value):
        return (WARN, value, "longer than usual", "ends %s, later than the usual %s" % (value, usual),
                "Read the date on the official page again. If it is right, ask the seller why it is longer.")
    text = "ends %s: with %s, it started about %d days ago" % (value, usual, started) if shortest == longest else \
        "ends %s (the usual time is %s)" % (value, usual)
    if started > 90:
        return (WARN, value, "about %d days ago" % started if shortest == longest else "shorter than usual", text,
                "Either the part was sold before, or the maker counts from the day it was made. "
                "Ask the seller, and get an invoice with today's date.")
    return (PASS, value, "about %d days ago" % started if shortest == longest else
            "fits the usual time", text, "")


def warranty_steps(part):
    """How a person checks this warranty: pairs of a short label and what to do."""
    w = WARRANTY[part]
    if w.by_serial:
        steps = [("Open", w.url), ("Type", best_serial(part) or "the S/N from the box")]
    else:
        steps = [("Proof", "the invoice or handover list names this part, the date and the warranty time"), ("Rules", w.url)]
    if w.years[0] == w.years[1]:
        ends = datetime.date.today() + datetime.timedelta(days=full_days(part)[1])
        good = "ends about %s from today, near %d-%02d" % (usual_time(part), ends.year, ends.month)
    else:
        good = "the usual time is %s" % usual_time(part)
    return steps + [("Good", good), ("Note", w.note)]


def warranty_result(part, value, quiet=False):
    status, ends, started, text, todo = rate_warranty(part, value)
    text = "%s warranty %s" % (part, text)
    now["warranties"].append((part, ends, started, status, text))
    add(status, area_of(part) + " warranty", text, todo, LOOKED, (part + " WARRANTY",), quiet)


def check_one_warranty(part):
    name = part + " WARRANTY"
    new_answer = name not in answers
    if new_answer and (name in retype or not serial_list.get(name)):
        say("\n  %-13s %s (warranty %d of %d)" % (part, next(ordered for x, ordered, *_ in PARTS if x.upper() == part),
                                                 list(WARRANTY).index(part) + 1, len(WARRANTY)))
        for n, (label, text) in enumerate(warranty_steps(part), 1):
            say("  %d. %-10s %s" % (n, label, text))
    value = text_for(name, name, "%s warranty: end date like 2029-12-28, or VALID, EXPIRED, NOT FOUND." % part,
                     "cannot check", type_warranty)
    value = warranty_value(value) or ""     # a saved answer can be damaged
    if new_answer and too_late(part, value):
        say("    %s: %s is later than the usual %s. Read the date again." % (part, value, usual_time(part)))
        value = type_warranty("%s warranty: type the end date again." % part, "it is really like this") or value
    answers[name] = value
    warranty_result(part, value)


def check_warranty():
    say("  No maker lets a script look this up. Open each page yourself, here or on your phone.")
    say("  Keep every invoice: without it, some makers count from the day the part was made.")
    say("  Keep the signed handover list too: the seller gives its 36 months only with that paper.")
    for part in WARRANTY:
        if part != "UPS":   # it can arrive later, so it has its own step
            check_one_warranty(part)


# ---------------------------------------------------------------- Things only a person can see

def check_by_eye():
    say("  Look at the PC with the seller. Only look: do not touch inside while it is on.")
    model, key = order_text("PSU MODEL", "Type the PSU brand and model from your QUOTATION.")
    if not model:
        add(NOT_EVALUATED, "PSU", "The PSU brand and model on your quotation are not known",
            "Write them in serials.txt after PSU MODEL, or ask the seller for them.", LOOKED, (key,))
    ask("PSU", "Does the power supply (PSU) label say %s1600W and Platinum?" % (model + ", " if model else ""),
        "Ask for the PSU box or label.", keys=(key,))
    ask("GPU cable", "Is the 16-pin GPU power cable the PSU's own cable, pushed fully in, with no gap?",
        "A loose 16-pin cable can melt at 600W. Ask the seller to fix it.")
    ask("Board power", "Are motherboard power sockets ATX_12V1, ATX_12V2, PCIE_12V3 and PCIE_12V4 all connected?",
        "The GIGABYTE manual asks for these four with one PSU.")
    ask("GPU slot", "Is the GPU in the slot marked PCIEX16_1?",
        "The GIGABYTE manual says a single graphics card goes in PCIEX16_1.")
    ask("Cooler", "Is the CPU cooler a Thermaltake AW420, with all 3 radiator fans spinning?",
        "You ordered a Thermaltake AW420.")
    ask("Case", "Is the case a Thermaltake CTE C750?", "You ordered a Thermaltake CTE C750.")


def check_ups():
    here = "Has the UPS arrived?"
    if yes_no(here) == "y":
        add(PASS, "UPS", "The UPS has arrived", "", LOOKED, (here,), quiet=True)
    else:
        say("    The UPS has not arrived yet. The PC cannot be OK before it is checked.")
        areas, late = ["UPS", "UPS serial", "UPS new", "UPS power"], "The UPS has not arrived yet"
        if answers.get("UPS WARRANTY") or serial_list.get("UPS WARRANTY"):
            check_one_warranty("UPS")
        else:
            areas.append("UPS warranty")
            now["warranties"].append(("UPS", "-", "not here yet", PENDING, late))
        for area in areas:
            add(PENDING, area, late, "Run this again when it is here. Your other answers are kept.", LOOKED, (here,), quiet=True)
        now["serials"].append(("UPS", serial_list.get("UPS", "-"), "not here yet", PENDING, late))
        return
    ask("UPS", "Does the UPS label say SRV3KI-E (with the -E), 3000VA / 2700W, 230V?",
        "You ordered APC SRV3KI-E. SRV3KI without -E is a weaker model (2400W).")
    check_sticker("UPS")
    made_info("UPS")
    guided_look("ups_log")      # before the battery test, which adds events
    guided_look("ups_look")
    check_one_warranty("UPS")
    ask("UPS power", "Is the PC plugged into the UPS, and the UPS plugged into the wall?",
        "The PC must get its power from the UPS. Ask the seller for the right cables.")
    say("  Battery test: charge the UPS first. Stop the GPU stress program and save your work.")
    say("  Then switch off the wall power for 10 seconds, and switch it on again.")
    say("  Your answers are saved, in case the PC turns off." if save_progress() else
        "  Your answers are NOT saved. Skip this test until files can be saved in this folder.")
    ask("UPS power", "Did the PC stay on while the wall power was off?",
        "Charge the UPS and test again. If the PC still turns off, the UPS or its cables have a problem.")


# ---------------------------------------------------------------- Ready?

STRESS_PROGRAMS = ("furmark", "FurMark", "gpu_burn", "gpu-burn", "glmark2", "vkmark")


def readiness():
    """What the PC and the list still need. Returns rows: (MISSING, CHECK or OK; text; what to do)."""
    rows = []

    def need(good, text, todo, word="MISSING"):
        rows.append(("OK" if good else word, text, "" if good else todo))
    need(os.geteuid() == 0, "Started with sudo", "Run: sudo python3 verify_pc.py --ready")
    need(smi("name") is not None, "NVIDIA driver works",
         "Run: sudo ubuntu-drivers install, then restart. This card needs the 'open' NVIDIA driver.")
    need(shutil.which("dmidecode"), "dmidecode is installed (reads the RAM)", "Run: sudo apt install dmidecode")
    need(cpu_temp() is not None, "CPU temperature can be read", "Use a newer Ubuntu version.")
    boot = read(PROC + "/cmdline").split()
    live = any("casper" in x for x in boot) and "persistent" not in boot
    need(not live, "Linux is installed, not a live USB stick",
         "A live USB stick forgets the NVIDIA driver after a restart. Install Ubuntu, or use a stick with persistence.")
    need(os.access(".", os.W_OK), "Reports can be saved in this folder", "Go to a folder where you can write.")
    need(any(shutil.which(x) for x in STRESS_PROGRAMS), "A GPU stress program is installed",
         "The heat test needs one, for example FurMark. If you have another program, ignore this.", "CHECK")
    sources = sign_sources()
    missing = [name for name, good in sources if not good]
    need(not missing, "Signs of use can be read (%d of %d)" % (len(sources) - len(missing), len(sources)),
         "Not readable now: %s. The check says what to do for each one." % ", ".join(missing), "CHECK")
    missing = [x for x in ("smartctl", "efibootmgr", "tpm2_readclock") if not shutil.which(x)]
    need(not missing, "Programs to check this script yourself are installed",
         "Missing: %s. Run: sudo apt install smartmontools efibootmgr tpm2-tools" % ", ".join(missing), "CHECK")
    empty = [x for x in BOX_NUMBERS if x not in serial_list]
    need(not empty, "Serial numbers from the boxes are in the list", "Still empty: %s." % ", ".join(empty))
    empty = [x for x in ORDER_TEXTS if x not in serial_list]
    need(not empty, "PSU and RAM models from the quotation are in the list", "Still empty: %s." % ", ".join(empty))
    empty = [x[:-9] for x in WARRANTY_NAMES if x not in serial_list]
    need(not empty, "Warranty answers are in the list", "Still empty: %s. The official links are in serial-guide.html. "
         "You can also answer during the check." % ", ".join(empty), "CHECK")
    return rows


def show_readiness(only_open=False):
    rows = [r for r in readiness() if not only_open or r[0] != "OK"]
    for word, text, todo in rows:
        say("  %s %s" % (paint({"OK": PASS, "CHECK": WARN}.get(word, NOT_EVALUATED), word, 13), text))
        if todo:
            say(textwrap.fill(todo, WIDTH + 2, initial_indent=" " * 16, subsequent_indent=" " * 16, break_on_hyphens=False))
    return sum(r[0] == "MISSING" for r in rows)


def check_ready():
    if show_readiness(only_open=True):
        say("  You can continue. What is missing here stays NOT_EVALUATED until you add it.")


# ---------------------------------------------------------------- Progress

def save_file(path, text):
    """Write a file safely. Returns an error, or None if it worked."""
    part = path + ".tmp"
    try:
        if os.path.lexists(part):
            os.remove(part)
        # As root, never follow a link that somebody left here.
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644), "wb") as f:
            f.write(text.encode("utf-8", "replace"))
            f.flush()
            os.fsync(f.fileno())
            if os.geteuid() == 0 and os.environ.get("SUDO_UID", "").isdigit():
                try:    # give it to the user who typed sudo, so their web browser can open it
                    os.fchown(f.fileno(), int(os.environ["SUDO_UID"]), int(os.environ.get("SUDO_GID", -1)))
                except OSError:
                    pass    # some disks have no owners
        os.replace(part, path)
    except OSError as e:
        return e
    return None


def identity():
    """Numbers that change when a part is replaced."""
    ssd = ordered_ssd()
    parts = {"GPU": smi("serial"), "SSD": read(ssd + "/serial") if ssd else "",
             "motherboard": read(SYS + "/class/dmi/id/board_serial"),
             "RAM": " ".join(sorted(s.get("Serial Number", "") for s in ram_sticks(run("dmidecode", "-t", "memory") or "")))}
    return {k: v for k, v in parts.items() if readable(v)}


def save_progress():
    """Keep the answers. Those that are not OK are marked, so the next run asks them again. True if saved."""
    global progress_warned
    if not progress_path:
        return False
    again = set()
    for step in steps.values():
        fresh = {k for r in step["results"] for k in r.keys}
        rows = step["results"] + [r for r in step["before"] if not fresh & set(r.keys)]
        again |= {k for r in rows if r.status not in (PASS, WARN) for k in r.keys}
    error = save_file(progress_path, json.dumps({
        "when": time.strftime("%Y-%m-%d %H:%M"), "parts": parts_now, "list": serial_list, "answers": answers,
        "again": sorted(again), "accepted": sorted(accepted), "heat": heat}, indent=1))
    if error and not progress_warned:
        progress_warned = True
        print("  Your progress cannot be saved here: %s" % error)
    return not error


def load_progress():
    """Continue an earlier check of this same PC, if the user wants that."""
    try:
        with open(progress_path, encoding="utf-8") as f:
            old = json.load(f)
        when, parts, again, listed = old["when"], dict(old["parts"]), set(old["again"]), dict(old["list"])
        kept = {str(k): str(v) for k, v in old["answers"].items() if k not in again}
        points, last_heat = {(str(a), str(t)) for a, t in old["accepted"]}, dict(old["heat"])
        if last_heat:
            last_heat = {"minutes": float(last_heat["minutes"]), "when": str(last_heat["when"]),
                         "rows": [list(Result(*r)) for r in last_heat["rows"]]}
    except FileNotFoundError:
        return
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        say("The saved progress cannot be read, so the check starts from the beginning.")
        return
    changed = [k for k in parts if k in parts_now and parts[k] != parts_now[k]]
    if changed:
        say("Not the same %s as in the saved check of %s. All questions start again." % (" and ".join(changed), when))
        return
    print("\nThis PC was already checked in part, on %s." % when)
    try:
        reply = input("  Enter = continue. n = start again (choose n if any part was changed since then): ")
    except EOFError:
        reply = ""
    if reply.strip().lower() in ("n", "no"):
        say("Starting from the beginning.")
        return
    say("Continuing the check of %s. Only open questions are asked again." % when)
    if points:
        say("Press Enter at a question you accepted unchecked, to keep it that way.")
    answers.update(kept)
    accepted.update(points)
    heat.update(last_heat)
    for name, value in parts.items():       # a number that cannot be read today is still remembered
        parts_now.setdefault(name, value)
    for name in LIST_NAMES:     # a correction in the file wins over an old answer
        if serial_list.get(name) and serial_list[name] != listed.get(name):
            answers.pop(box_key(name), None)
            answers.pop("quotation " + name, None)
            answers.pop(name, None)


# ---------------------------------------------------------------- Result

def worst(statuses):
    return next((s for s in WORST_FIRST if s in statuses), NOT_EVALUATED)


def title(area):
    """GPU -> GPU model, GPU new -> GPU new or used."""
    if any(area == name for name, *_ in PARTS):
        return area + " model"
    return area + " or used" if area.endswith(" new") else area


def final_results():
    """Every result, plus one for each check that never ran, with accepted items marked."""
    rows = found("results")
    done = {r.area for r in rows}
    rows += [Result(NOT_EVALUATED, a, "This was not checked", "Solve the other points, then run this again.", MEASURED, ())
             for a in AREAS if a not in done]
    return [r._replace(status=ACCEPTED) if r.status in (NOT_EVALUATED, PENDING) and (r.area, r.text) in accepted else r
            for r in rows]


def verdict(rows):
    statuses = [r.status for r in rows]
    if FAIL in statuses:
        return FAIL, "NOT OK"
    if worst(statuses) in (NOT_EVALUATED, PENDING):
        return NOT_EVALUATED, "NOT COMPLETE"
    warnings, unchecked = (len({(r.area, r.text) for r in rows if r.status == x}) for x in (WARN, ACCEPTED))
    notes = []
    if warnings:
        notes.append("%d WARNING%s" % (warnings, "S" * (warnings > 1)))
    if unchecked:
        notes.append("%d ITEM%s YOU ACCEPTED UNCHECKED" % (unchecked, "S" * (unchecked > 1)))
    return (WARN, "OK, WITH " + " AND ".join(notes)) if notes else (PASS, "OK")


def box(rows, areas, new=False):
    """One answer of the result: status, the word to show, and how it is known."""
    mine = [r for r in rows if r.area in areas]
    status = worst([r.status for r in mine])
    word = "LOOKS NEW" if status == PASS and new else LABELS.get(status, status)    # nobody can prove more than this
    if status == NOT_EVALUATED:
        how = "only partly checked" if any(r.status in (PASS, WARN) for r in mine) else "no proof yet"
    elif status in (ACCEPTED, PENDING):
        how = {ACCEPTED: "not checked", PENDING: "not here yet"}[status]
    else:
        how = " and ".join(h for h in (MEASURED, LOOKED) if any(r.how == h for r in mine))
    return status, word, how


def proof_strength(name):
    return PROOF.get(name, "Weak")


def explain(rows):
    """One sentence under the final answer."""
    status = verdict(rows)[0]
    if status == FAIL:
        return "Do not accept or pay for the PC yet. Show the list of problems to the seller."
    if status == NOT_EVALUATED:
        if not any(r.status == NOT_EVALUATED for r in rows):
            return "Only the UPS is left. Run this again when it is here."
        return "Some answers have no proof yet. Do the open steps, then run this again."
    return "No problem was found. Read the notes first." if status == WARN else \
        "Every answer has proof. For \"New?\", look how strong the proof is."


def open_points(rows):
    """What is not OK, worst first. The same text for several areas is one point."""
    points = collections.OrderedDict()
    for r in sorted((r for r in rows if r.status != PASS), key=lambda r: WORST_FIRST.index(r.status)):
        same = r.text if r.status in (PENDING, ACCEPTED) and r.keys else (r.area, r.text)
        points.setdefault((r.status, same), []).append(r)
    return list(points.values())


def point_title(point):
    areas = {r.area for r in point}
    return title(areas.pop()) if len(areas) == 1 else "UPS"     # only the UPS puts one text on several areas


def serial_table():
    """Show both numbers side by side, and point at the characters that are different."""
    words = {PASS: "MATCH", FAIL: "NO MATCH", WARN: "ASK SELLER"}
    say("\n  SERIAL NUMBERS")
    say("  %-13s%-26s%-20s%s" % ("PART", "ON THE BOX OR LIST", "ON THE PART", "RESULT"))
    say("  " + "-" * WIDTH)
    for part, box_text, inside, status, text in found("serials"):
        if status in (NOT_EVALUATED, PENDING) and (area_of(part) + " serial", text) in accepted:
            status = ACCEPTED
        say("  %-13s%-25s %-19s %s" % (part, box_text, inside, paint(status, words.get(status))))
        if part == "SSD" and status == PASS and inside != "checked by eye" and clean_serial(box_text) != clean_serial(inside):
            say("  %-13s(normal: the box leaves out the last character)" % "")
        if status == FAIL and inside != "checked by eye" and len(box_text) == len(inside) and box_text != inside:
            marks = "".join("^" if a != b else " " for a, b in zip(box_text, inside))
            say("  %-13s%s different here" % ("", paint(FAIL, marks)))


def part_signs(name=None):
    """The signs of one part or of all parts, in a fixed order: (sign, what was found, status, text)."""
    rows = {key: (SIGNS[key], fact, ACCEPTED if status in (NOT_EVALUATED, PENDING) and (SIGNS[key].part + " new", text) in accepted
                  else status, text) for key, fact, status, text in found("signs")}
    return [rows[key] for key in SIGNS if key in rows and name in (None, SIGNS[key].part)]


def sign_table():
    words = {PASS: "OK", WARN: "ASK SELLER"}
    say("\n  SIGNS OF USE")
    say("  %-13s%-32s%-22s%s" % ("PART", "SIGN", "FOUND", "RESULT"))
    say("  " + "-" * WIDTH)
    for sign, fact, status, _ in part_signs():
        say("  %-13s%-31s %-21s %s" % (sign.part, sign.name, textwrap.shorten(fact, 21, placeholder="..."), paint(status, words.get(status))))


def warranty_link(area):
    """The name and address of the official page for an area like 'GPU warranty', or None."""
    w = WARRANTY.get(area[:-9].upper()) if area.endswith(" warranty") else None
    return (w.page, w.url) if w else None


def warranty_table():
    words = {PASS: "OK", FAIL: "EXPIRED", WARN: "ASK SELLER"}
    say("\n  WARRANTY")
    say("  %-13s%-14s%-29s%s" % ("PART", "ENDS ON", "STARTED", "RESULT"))
    say("  " + "-" * WIDTH)
    for part, ends, started, status, text in found("warranties"):
        if status in (NOT_EVALUATED, PENDING) and (area_of(part) + " warranty", text) in accepted:
            status = ACCEPTED
        say("  %-13s%-14s%-29s%s" % (part, ends, started, paint(status, words.get(status))))


def summary(page_path=None):
    """Result screen. The answer comes last, because that is where the eye is in a terminal."""
    rows = final_results()
    short = {"measured and you looked": "measured + look", "only partly checked": "partly checked"}
    say("\n  %-12s%s" % ("PART", "".join(q.upper().ljust(16) for q, _ in QUESTIONS).rstrip()))
    say("  " + "-" * (12 + 16 * len(QUESTIONS)))
    for name, *_ in PARTS:
        cells = [box(rows, (name + end,), end == " new") for _, end in QUESTIONS]
        cells = [(s, word, proof_strength(name).lower() + " proof" if end == " new" and s in (PASS, WARN, FAIL) else how)
                 for (s, word, how), (_, end) in zip(cells, QUESTIONS)]
        say("  %-12s%s" % (name, "".join(paint(s, word, 16) for s, word, _ in cells).rstrip()))
        say("  %-12s%s" % ("", "".join(short.get(how, how).ljust(16) for _, _, how in cells).rstrip()))
    say("\n  %-32s%s" % ("INSTALLED AND WORKING?", "RESULT"))
    say("  " + "-" * WIDTH)
    for name, areas in SETUP:
        status, word, how = box(rows, areas)
        say("  %-32s%s %s" % (name, paint(status, word, 13), how))

    if found("serials"):
        serial_table()
    if found("signs"):
        sign_table()
    if found("warranties"):
        warranty_table()

    points = open_points(rows)
    if points:
        say("\n  WHAT TO DO (show this list to the seller)")
        say("  " + "-" * WIDTH)
    for n, point in enumerate(points, 1):
        say("  %d. %s - %s" % (n, paint(point[0].status), point_title(point)))
        for label, value in (("Found: ", point[0].text), ("Do:    ", point[0].todo)):
            if value:
                say(textwrap.fill(value, WIDTH + 2, initial_indent="     " + label, subsequent_indent=" " * 12))
        if warranty_link(point[0].area):
            say("     Link:  " + warranty_link(point[0].area)[1])     # never broken over two lines

    say("\n  " + "=" * WIDTH)
    for question, end in QUESTIONS:
        status, word = verdict([r for r in rows if r.area in [name + end for name, *_ in PARTS]])
        say("   %-26s%s" % (question, paint(status, "LOOKS NEW" if end == " new" and word == "OK" else word)))
    say("   %-26s%s" % ("Installed and working?", paint(*verdict([r for r in rows if r.area in AREAS[ANSWERS:]]))))
    status, word = verdict(rows)
    say("\n   %-26s%s" % ("THE WHOLE PC", paint(status, word)))
    say()
    say(textwrap.fill(explain(rows), WIDTH, initial_indent="   ", subsequent_indent="   "))
    say("   %d of %d answers have proof." % (proven(rows), ANSWERS))
    for area, text in collections.OrderedDict(((r.area, r.text), 1) for r in rows if r.status == ACCEPTED):
        say(textwrap.fill("You accepted unchecked: %s (%s)" % (title(area), text), WIDTH + 2,
                          initial_indent="   ", subsequent_indent="     "))
    if page_path:
        say("\n   To see the proof for each part, open this file in a web browser:")
        say("   " + page_path)
    say("  " + "=" * WIDTH)
    return {FAIL: 1, NOT_EVALUATED: 2}.get(status, 0)


def proven(rows):
    return sum(box(rows, (a,))[0] in (PASS, WARN) for a in AREAS[:ANSWERS])


PAGE_STYLE = """
:root { --bag:#cfd8dd; --ink:#14212a; --soft:#465761; --paper:#fff; --line:#9fb0b9; --marker:#ffe03d;
  --good:#0b6b3a; --bad:#b3261e; --warn:#7a4b00; --action:#0f4c75; --num:ui-monospace,"Ubuntu Mono",Consolas,Menlo,monospace; }
* { box-sizing:border-box; }
body { margin:0; background:var(--bag); color:var(--ink); font:1.0625rem/1.5 Ubuntu,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif; }
.example { background:var(--marker); padding:.5rem 1rem; text-align:center; font-weight:700; }
main { max-width:62rem; margin:0 auto; padding:1.5rem 1rem 4rem; }
h1 { font-size:clamp(1.75rem,5vw,2.6rem); line-height:1.15; margin:0 0 .25rem; }
h2 { font-size:1.35rem; margin:2.25rem 0 .5rem; }
p { margin:0 0 .5rem; max-width:62ch; }
.soft { color:var(--soft); }
.answer { background:var(--paper); border-left:.75rem solid; border-radius:6px; padding:1.25rem 1.5rem; }
.answer p:last-child { margin:0; }
.answer.PASS { border-color:var(--good); } .answer.FAIL { border-color:var(--bad); } .answer { border-color:var(--warn); }
.PASS > b, .PASS h1 { color:var(--good); } .FAIL > b, .FAIL h1 { color:var(--bad); }
.WARN > b, .NOT_EVALUATED > b, .PENDING > b, .ACCEPTED > b, .WARN h1, .NOT_EVALUATED h1 { color:var(--warn); }
ol.now { background:var(--paper); border-radius:6px; margin:0; padding:1rem 1.25rem 1rem 2.75rem; }
ol.now li + li { margin-top:.75rem; }
ol.now span { display:block; overflow-wrap:anywhere; }
.head, summary { display:grid; grid-template-columns:1.1fr repeat(4,1fr) 1.5rem; gap:.75rem; align-items:center; padding:.625rem 1rem; }
.pc .head, .pc summary { grid-template-columns:2.2fr 2fr 1.5rem; }
.head { font-weight:700; color:var(--soft); }
details { background:var(--paper); border-radius:6px; margin-bottom:.375rem; }
summary { cursor:pointer; list-style:none; min-height:48px; }
summary::-webkit-details-marker { display:none; }
summary::after { content:"+"; font-weight:700; font-size:1.25rem; color:var(--action); text-align:right; }
details[open] > summary::after { content:"\\2212"; }
.cell b { display:block; line-height:1.25; }
.cell small { color:var(--soft); }
.cell i { display:none; font-style:normal; font-size:.875rem; color:var(--soft); }
.more { border-top:1px solid var(--line); padding:1rem; display:grid; grid-template-columns:repeat(2,minmax(0,1fr)); gap:1.5rem; }
a { color:var(--action); }
.pc .more { grid-template-columns:minmax(0,1fr); }
.more h3 { margin:0 0 .5rem; font-size:1.0625rem; }
.more h4 { margin:.75rem 0 .125rem; font-size:.9375rem; font-weight:400; color:var(--soft); }
.more p, .more li { overflow-wrap:anywhere; }
.more ul, .more ol { margin:0; padding-left:1.25rem; }
.num { font-family:var(--num); }
mark { background:var(--marker); color:inherit; font-weight:700; }
.wide { grid-column:1/-1; }
.sign { display:grid; grid-template-columns:1.1fr 1.2fr 1fr 1.1fr 1.6fr; gap:.75rem; padding:.625rem 0; border-top:1px solid var(--line); }
.sign > div { overflow-wrap:anywhere; } .sign i { display:none; font-style:normal; font-size:.875rem; color:var(--soft); }
.sign b { display:block; } .sign.names { border:0; padding-bottom:.25rem; color:var(--soft); font-size:.9375rem; }
.sign.PASS b, .sign.FAIL b, .sign.WARN b, .sign.NOT_EVALUATED b, .sign.PENDING b, .sign.ACCEPTED b { color:var(--warn); }
.sign.PASS b { color:var(--good); } .sign.FAIL b { color:var(--bad); }
ol.three { list-style-position:inside; margin:0; padding:0; display:grid; grid-template-columns:repeat(3,minmax(0,1fr)); gap:.375rem; }
ol.three li { background:var(--paper); border-radius:6px; padding:.875rem 1rem; overflow-wrap:anywhere; }
.command { display:block; font-family:var(--num); background:#eef2f4; border-radius:4px; padding:.375rem .5rem; margin:.25rem 0 .5rem; }
.key { display:grid; grid-template-columns:repeat(2,1fr); gap:1rem; } .key > div { background:var(--paper); border-radius:6px; padding:.875rem 1rem; }
:focus-visible { outline:3px solid var(--action); outline-offset:2px; }
@media (max-width:44rem) {
  .head, .sign.names { display:none; } .more, .key, ol.three { grid-template-columns:minmax(0,1fr); }
  .sign { grid-template-columns:repeat(2,minmax(0,1fr)); } .sign i { display:block; }
  .sign > :first-child, .sign > :nth-child(2), .sign > :last-child { grid-column:1/-1; }
  summary { grid-template-columns:repeat(2,1fr); position:relative; } summary > strong { grid-column:1/-1; }
  .cell { align-self:start; } .cell i { display:block; }
  summary::after { position:absolute; right:1rem; top:.5rem; }
}
"""


def number_pair(part, box_text, inside):
    """Two serial numbers for the page, with the different characters marked."""
    a, b = html.escape(box_text), html.escape(inside)
    if len(box_text) == len(inside) and box_text != inside and re.search(r"\d", inside):
        a, b = ("".join("<mark>%s</mark>" % html.escape(x) if x != y else html.escape(x) for x, y in zip(p, q))
                for p, q in ((box_text, inside), (inside, box_text)))
    name = "%s: " % part if part.startswith("RAM") else ""
    return "<p class=num>%s%s</p>" % (name, a), "<p class=num>%s%s</p>" % (name, b)


def page_link(area):
    link = warranty_link(area)
    return "<a href='%s' target=_blank rel='noopener noreferrer'>%s</a>" % (html.escape(link[1]), html.escape(link[0])) if link else ""


def page_lines(rows):
    return "".join("<li class=%s><b>%s</b> %s%s</li>" % (
        r.status, html.escape(LABELS.get(r.status, r.status)), html.escape(r.text),
        " <span class=soft>%s</span>" % html.escape(r.todo) if r.todo else "") for r in rows)


def page_signs(mine, name, question):
    """Every sign of use of one part: what was found, what to expect, and how to check it."""
    signs, todo = part_signs(name), {r.text: r.todo for r in mine}
    out = ["<div class=wide><h3>%s</h3>" % question]
    if signs:
        out.append("<p class=soft>%s proof: %s</p><div class='sign names'><div>Sign</div><div>Found</div><div>New looks like</div>"
                   "<div>Used looks like</div><div>Check it yourself</div></div>" % (proof_strength(name), {
                       "Strong": "this part counts its own use.", "Medium": "this part keeps some traces of its past.",
                       "Weak": "this part keeps no trace that shows use. The seller's promise on paper protects you."}[proof_strength(name)]))
    for sign, fact, status, text in signs:
        word = "NOT CHECKED" if status == NOT_EVALUATED else LABELS.get(status, status)
        out.append("<div class='sign %s'><div><strong>%s</strong></div><div><i>Found</i><b>%s</b>%s%s</div><div><i>New looks like</i>%s</div>"
                   "<div><i>Used looks like</i>%s</div><div><i>Check it yourself</i>%s</div></div>" % (
                       (status, html.escape(sign.name), html.escape(word), html.escape(fact[:1].upper() + fact[1:]),
                        "<br><span class=soft>%s</span>" % html.escape(todo[text]) if todo.get(text) else "")
                       + tuple(html.escape(x[:1].upper() + x[1:]) for x in (sign.fresh, sign.used, sign.check))))
    texts = {text for *_, text in signs}
    rest = page_lines([r for r in mine if r.text not in texts])
    return "".join(out) + ("<ul>%s</ul>" % rest if rest else "") + "</div>"


def page_box(rows, name, ordered, question, end, steps_to_check):
    """One of the four answers inside an opened part."""
    mine = [r for r in rows if r.area == name + end]
    if end == " new":
        return page_signs(mine, name, question)
    wanted, seen = "<p>%s</p>" % html.escape(ordered), ""
    if end == " serial":
        pairs = [number_pair(p, b, i) for p, b, i, *_ in found("serials") if area_of(p) == name]
        wanted = "".join(p[0] for p in pairs) or "<p>Not known</p>"
        seen = "<h4>On the part</h4>" + "".join(p[1] for p in pairs) if pairs else ""
    if end == " warranty":
        wanted = "<p>%s</p>" % html.escape(usual_time(name.upper()))
        seen = "<h4>Official page</h4><p>%s</p>" % page_link(name + end)
    lines = page_lines(mine)
    return ("<div><h3>%s</h3><h4>%s</h4>%s%s<h4>Result</h4><ul>%s</ul><h4>Check it yourself</h4><ol>%s</ol></div>" % (
        question, {" serial": "On the box or list", " warranty": "Usual full time"}.get(end, "Ordered"), wanted, seen, lines,
        "".join("<li>%s</li>" % html.escape(s) for s in steps_to_check)))


def page_cell(rows, areas, question="", new=False):
    status, word, how = box(rows, areas, new)
    word = {NOT_EVALUATED: "NOT CHECKED"}.get(status, word)
    if new and status in (PASS, WARN, FAIL):
        how = "%s: %s" % (proof_strength(areas[0][:-4]), how)
    return "<span class='cell %s'><i>%s</i><b>%s</b><small>%s</small></span>" % (
        status, question, word, how[:1].upper() + how[1:])


def result_page(example=False):
    """The result as one HTML file. It needs no internet and no script."""
    rows = final_results()
    status, word = verdict(rows)
    points = open_points(rows)
    count = "%d of %d answers have proof. %d open point%s." % (proven(rows), ANSWERS, len(points), "" if len(points) == 1 else "s")
    out = ["<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
           "<meta name=viewport content='width=device-width, initial-scale=1'>"
           "<meta http-equiv=Content-Security-Policy content=\"default-src 'none'; style-src 'unsafe-inline'\">"
           "<title>PC check: %s</title><style>%s</style></head><body>" % (html.escape(word), PAGE_STYLE)]
    if example:
        out.append("<div class=example>EXAMPLE ONLY. This PC was not checked.</div>")
    out.append("<main><section class='answer %s'><h1>%s</h1><p>%s</p><p class=soft>%s Checked on %s.</p></section>" % (
        status, html.escape(word), html.escape(explain(rows)), count, time.strftime("%Y-%m-%d %H:%M")))
    if points:
        out.append("<h2>Do this now</h2><ol class=now>")
        for point in points:
            r = point[0]
            out.append("<li class=%s><b>%s</b> <strong>%s</strong><span>%s</span><span class=soft>%s</span>%s</li>" % (
                r.status, html.escape(LABELS.get(r.status, "NOT CHECKED" if r.status == NOT_EVALUATED else r.status)),
                html.escape(point_title(point)), html.escape(r.text), html.escape(r.todo), page_link(r.area)))
        out.append("</ol>")
    proofs = found("proofs")
    if proofs:
        out.append("<h2>Check this script yourself</h2><p>Type each command in a terminal. It uses another program. "
                   "The same value: you can trust the measured answers. Another value: stop and ask.</p><ol class=three>")
        out += ["<li><strong>%s</strong><span class=command>%s</span>You must see <b>%s</b></li>" % tuple(html.escape(x) for x in row)
                for row in proofs]
        out.append("</ol>")
    out.append("<h2>Every part, four questions</h2><p>Open a part to see the proof and how to check it yourself. "
               "Only the warranty links need internet.</p>"
               "<div class=head><span>Part</span>%s<span></span></div>" % "".join("<span>%s</span>" % q for q, _ in QUESTIONS))
    for name, ordered, *how_to in PARTS:
        ordered += "".join(", " + (answers.get("quotation " + x) or serial_list.get(x, "")) for x in ORDER_TEXTS
                           if x == name + " MODEL" and (answers.get("quotation " + x) or serial_list.get(x)))
        how_to.append(())       # the signs of use say it themselves
        how_to.append(["%s: %s" % (label, text) for label, text in warranty_steps(name.upper()) if not text.startswith("https:")])
        bad = any(r.status == FAIL and r.area in [name + end for _, end in QUESTIONS] for r in rows)
        out.append("<details%s><summary><strong>%s</strong>%s</summary><div class=more>%s</div></details>" % (
            " open" if bad else "", name,
            "".join(page_cell(rows, (name + end,), q, end == " new") for q, end in QUESTIONS),
            "".join(page_box(rows, name, ordered, q, end, s) for (q, end), s in zip(QUESTIONS, how_to))))
    out.append("<h2>Installed and working?</h2><p>These checks are about the whole PC.</p><div class=pc>")
    for name, areas in SETUP:
        out.append("<details><summary><strong>%s</strong>%s</summary><div class=more><ul>%s</ul></div></details>" % (
            name, page_cell(rows, areas), "".join("<li class=%s><b>%s</b> %s <span class=soft>%s</span></li>" % (
                r.status, html.escape(LABELS.get(r.status, r.status)), html.escape(r.text), html.escape(r.todo))
                for r in rows if r.area in areas)))
    out.append("</div><h2>What the words mean</h2><div class=key>"
               "<div><b>Measured</b><br>The script read it from the part itself. This is the strongest proof.</div>"
               "<div><b>You looked</b><br>You compared it by eye and answered. It is only as good as the look.</div>"
               "<div><b>Not checked</b><br>Nobody knows yet. The PC cannot be OK while this is here. "
               "The text report calls it NOT_EVALUATED.</div>"
               "<div><b>Looks new</b><br>No sign of use was found. Nobody can prove more than this.</div>"
               "<div><b>Strong, medium or weak proof</b><br>Strong: the part counts its own use. Medium: it keeps some traces. "
               "Weak: there is only a date or your own look.</div>"
               "<div><b>Warning</b><br>There can be a good reason. Ask the seller to explain, before you pay.</div></div></main></body></html>")
    return "\n".join(out)


# ---------------------------------------------------------------- Correct and accept

def review(plan):
    """Before the result: answer again, repeat a check, or accept something without a check."""
    everything = False
    while True:
        rows = final_results()
        points = [[r] for r in rows if r.keys] if everything else open_points(rows)
        print("\n%s" % ("All your answers:" if everything else "Before the result: these points are not OK."
                        if points else "Before the result: every point is OK."))
        for n, point in enumerate(points, 1):
            print(textwrap.fill("%s: %s" % (point_title(point), point[0].text), WIDTH + 10,
                                initial_indent="  %2d. %s " % (n, paint(point[0].status, width=13)), subsequent_indent=" " * 20))
        print("\n  1       answer or check point 1 again\n  a 1     accept point 1 without a check" if points else "")
        print("  all     show all your answers, to correct one\n  Enter   show the result")
        try:
            reply = input("  Your choice: ").strip().lower()
        except EOFError:
            return
        if not reply:
            return
        if reply == "all":
            everything = True
            continue
        m = re.match(r"(a(?:ccept)?\s*)?(\d+)$", reply)
        if not m or not 1 <= int(m.group(2)) <= len(points):
            print("  Type a number from the list, for example 1 or a 1.")
            continue
        everything, point = False, points[int(m.group(2)) - 1]
        if not m.group(1):
            check_again(plan, point)
        elif point[0].status in (NOT_EVALUATED, PENDING):
            accepted.update((r.area, r.text) for r in point)
            print("  You accepted this without a check: %s" % ", ".join(title(r.area) for r in point))
            save_progress()
        elif point[0].status == ACCEPTED:
            print("  You already accepted this one. To check it after all, type only its number.")
        else:
            print("  You can only accept points that were not checked. This one was checked: %s." % LABELS[point[0].status])


def check_again(plan, point):
    accepted.difference_update({(r.area, r.text) for r in point})
    number = next((n for n in steps if any((r.area, r.text) == (point[0].area, point[0].text)
                                           for r in steps[n]["results"])), None)
    if number is None:
        print("  This check did not run, because of another point. Solve that one first.")
        return
    for r in point:
        for key in r.keys:
            answers.pop(key, None)
            retype.add(key)
    if plan[number - 1][0] == HEAT_STEP:
        heat.clear()
    run_step(plan, number)


def run_step(plan, number):
    name, check = plan[number - 1]
    begin(number)
    say("\nStep %d of %d: %s" % (number, len(plan), name))
    check()
    now["before"] = []
    save_progress()


# ---------------------------------------------------------------- Example

DEMO_TEXTS = {
    "GPU": "Hardware ID 10de:2bb1 = " + NVIDIA_IDS["2bb1"],
    "SSD": "Samsung SSD 9100 PRO 2TB, 2.00 TB",
    "CPU": "AMD Ryzen Threadripper PRO 9965WX 24-Cores",
    "Motherboard": "Gigabyte Technology Co., Ltd. / TRX50 AI TOP",
    "RAM": "RAM part number is EXAMPLE-64G56, the same as your quotation",
    "BIOS": "BIOS F11 (07/04/2025), F10 or newer is needed",
    "PCIe": "GPU slot runs x16 and supports PCIe Gen5",
    "GPU settings": "ECC memory protection is on",
    "GPU load": "GPU ran at up to 588 W and 78 C without slowing down",
    "Cooling": "CPU stayed at or below 78 C for 10 minutes (limit 95 C)",
    "Stability": "0 hardware errors in the system log",
    "RAM setup": "RAM is running at 5600 MT/s",
    "SSD link": "SSD link 32 GT/s x4 (expected 32 GT/s x4 = PCIe Gen5)",
    "Other drives": "No other drive inside",
}


DEMO_FOUND = {
    "gpu_rows": "0", "gpu_errors": "0, and 0 corrected", "ssd_hours": "9 hours", "ssd_data": "0.05 TB and 0.02 TB, 0% worn",
    "ssd_fit": "9 starts in 9 hours, its test log is empty", "ssd_faults": "0 faults, 2 power cuts", "cpu_date": "week 18 of 2026",
    "mb_start": "none", "mb_time": "11 hours, 14 starts", "mb_made": "week 20 of 2026", "ram_made": "week 41 of 2026",
    "ups_made": "week 20 of 2026",
}
DEMO_USED = {
    "ssd_hours": (FAIL, "5,136 hours", "This SSD was used before. Ask the seller for a new one."),
    "ssd_data": (FAIL, "18.20 TB and 22.40 TB, 2% worn", "This SSD was used before. Ask the seller for a new one."),
    "ssd_fit": (PASS, "380 starts in 5136 hours, its test log is empty", ""),
    "gpu_rows": (WARN, "6", "A new card should have 0. The repairs stay for the life of the card. Ask the seller to explain."),
    "mb_start": (WARN, "Windows Boot Manager", "Ask the seller: was it a test drive, or an earlier setup of this SSD? "
                 "If not, the board was used in another PC."),
    "ram_made": (WARN, "week 10 of 2023", "Old for new sticks. Ask the seller if they were used or returned."),
}


def demo(kind):
    """Show the result screen and page with made-up results, so you know what to expect."""
    begin(1)
    numbers = {"GPU": "1790000000028", "SSD": "S7YANJ0X100001K", "CPU": "9EX0000000001", "MOTHERBOARD": "SN262000000001",
               "RAM 1": "0A1B2C01", "RAM 2": "0A1B2C02", "PSU": "PS00000001", "COOLER": "CL00000001",
               "CASE": "CA00000001", "UPS": "9S2620T00001"}
    boxes = dict(numbers, SSD=numbers["SSD"][:-1])
    special = {}
    if kind == "notok":
        special["GPU"] = (FAIL, "Hardware ID 10de:2bb4 = " + NVIDIA_IDS["2bb4"],
                          "WRONG CARD. You ordered 10de:2bb1, RTX PRO 6000 Blackwell Workstation Edition.")
    if kind == "serial":
        boxes["GPU"] = "1790000000099"
        special["GPU serial"] = (FAIL, "GPU serial does NOT MATCH: inside %s, box or list %s" % (numbers["GPU"], boxes["GPU"]), SERIAL_HELP)
    if kind == "incomplete":
        boxes["CPU"], numbers["CPU"] = "-", "not checked"
        special["CPU serial"] = (NOT_EVALUATED, "CPU serial: the number on the box is not known",
                                 "Write the S/N from the box in serials.txt. " + NO_STICKER)
        special["SSD warranty"] = None
        special["GPU load"] = (NOT_EVALUATED, "GPU was not under full load (highest 35 W of 600 W)",
                               "Run this again while a GPU stress program is running.")
    for part in BOX_NUMBERS:
        area, by_eye = area_of(part) + " serial", part in ("PSU", "COOLER", "CASE", "CPU", "UPS")
        status = special.get(area, (PASS,))[0]
        now["serials"].append((part, boxes[part], "checked by eye" if by_eye and status == PASS else numbers[part], status, ""))
        if status == PASS:
            add(PASS, area, "%s serial MATCHES: %s" % (part, numbers[part]), how=LOOKED if by_eye else MEASURED, quiet=True)
    for part, w in WARRANTY.items():
        ends = datetime.date.today() + datetime.timedelta(days=full_days(part)[0])
        warranty_result(part, "" if area_of(part) + " warranty" in special else ends.isoformat(), quiet=True)
    for key in SIGNS:
        by_eye = key not in DEMO_FOUND
        status, fact, todo = DEMO_USED.get(key, ()) if kind == "used" and key in DEMO_USED else (
            PASS, "you chose: new" if by_eye else DEMO_FOUND[key], "")
        add_sign(key, status, fact, todo=todo, how=LOOKED if by_eye or key in ("cpu_date", "ups_made") else MEASURED, quiet=True)
    used = kind == "used"
    now["proofs"] += [("SSD hours", "sudo smartctl -A /dev/nvme0", "Power On Hours: %s (or a little more: it keeps counting)" % ("5,136" if used else "9")),
                      ("GPU repairs", "nvidia-smi -q -d ROW_REMAPPER",
                       "Correctable Error: %d, Uncorrectable Error: %d" % ((4, 2) if used else (0, 0))),
                      ("Start list", "efibootmgr -v", "2 lines with HD(" if used else "1 line with HD(")]
    for area in AREAS:
        if area.endswith((" warranty", " new")):
            continue
        if area in special:
            status, text, todo = special[area]
            add(status, area, text, todo, quiet=True)
        elif not area.endswith(" serial"):
            add(PASS, area, DEMO_TEXTS.get(area, "You answered: yes"), how=MEASURED if area in DEMO_TEXTS else LOOKED, quiet=True)
    path = os.path.abspath("verify_pc_example_%s.html" % kind)
    say("\n  *** EXAMPLE ONLY - THIS PC WAS NOT CHECKED ***")
    error = save_file(path, result_page(example=True))
    summary(None if error else path)
    say("  *** EXAMPLE ONLY - THIS PC WAS NOT CHECKED ***\n")
    return 2


# ---------------------------------------------------------------- Start

def full_check(minutes):
    plan = [
        ("Is everything ready?", check_ready),
        ("GPU", check_gpu),
        ("CPU", check_cpu),
        ("Motherboard and BIOS", check_board),
        ("RAM", check_ram),
        ("SSD and other drives", check_ssd),
        (HEAT_STEP, lambda: heat_test(minutes)),
        ("Serial numbers", check_serials),
        ("New or used", check_new),
        ("Warranty", check_warranty),
        ("Look at the PC", check_by_eye),
        ("UPS", check_ups),
    ]
    for number in range(1, len(plan) + 1):
        run_step(plan, number)
    review(plan)

    path = os.path.abspath(time.strftime("verify_pc_result_%Y%m%d_%H%M"))
    begin(len(plan) + 1)
    page_error = save_file(path + ".html", result_page())
    code = summary(None if page_error else path + ".html")
    if page_error:
        say("The result page could not be saved: %s" % page_error)
    error = save_file(path + ".txt", "\n".join(found("log")) + "\n")
    print("Report could not be saved: %s" % error if error else "Text report: %s.txt" % path)
    return code


def main():
    global progress_path
    p = argparse.ArgumentParser(description="Check that a new PC matches the quotation.")
    p.add_argument("--ready", action="store_true", help="only show what is still missing before the check")
    p.add_argument("--minutes", type=float, default=FULL_HEAT_MINUTES,
                   help="length of the heat test (default %d)" % FULL_HEAT_MINUTES)
    p.add_argument("--serials", metavar="FILE", help="serial number list (default: serials.txt next to this script)")
    p.add_argument("--demo", choices=["ok", "notok", "serial", "used", "incomplete"], help="show an example result, check nothing")
    args = p.parse_args()
    if args.demo:
        return demo(args.demo)
    if not sys.platform.startswith("linux"):
        sys.exit("This script needs Linux. Install Ubuntu on the new PC and run it there.")
    if os.geteuid() != 0 and not args.ready:
        print("Please run it like this:  sudo python3 verify_pc.py")
        return 2

    say("PC check, " + time.strftime("%Y-%m-%d %H:%M"))
    serial_file = args.serials or os.path.join(os.path.dirname(os.path.abspath(__file__)), "serials.txt")
    if args.serials or os.path.exists(serial_file):
        problems = load_serials(serial_file)
        if problems:
            print("\nPlease fix your serial number list, then run this again:")
            print("\n".join("  " + x for x in problems))
            return 2
        say("Serial list: %s, filled in: %s" % (
            os.path.basename(serial_file), ", ".join(serial_list) or "nothing yet"))
    else:
        say("No serials.txt found. You can type the serial numbers later.")
    if args.ready:
        missing = show_readiness()
        say("\n  " + (paint(NOT_EVALUATED, "NOT READY: %d missing" % missing) if missing else paint(PASS, "READY")))
        return 2 if missing else 0

    progress_path = os.path.abspath("verify_pc_progress.json")
    try:
        parts_now.update(identity())
        load_progress()
        return full_check(args.minutes)
    except KeyboardInterrupt:
        if not answers:     # stopped before the first question: keep what an earlier run saved
            print("\n\nStopped.")
        elif save_progress():
            print("\n\nStopped. Your answers are saved in %s" % progress_path)
            print("Run the same command in this folder to continue.")
        else:
            print("\n\nStopped. Your answers are NOT saved, because files cannot be saved in this folder.")
        return 2


if __name__ == "__main__":
    sys.exit(main())
