"""The signs of use. The answer to "is it new?" is made of these.

"New" can never be proven. 'fresh' and 'used' say what to expect, and 'check' is how a person can look at it
without this app. {ssd[warn_over_data_tb]} is an entry of the order file.
"""
from typing import NamedTuple


class Sign(NamedTuple):
    part: str
    name: str
    fresh: str
    used: str
    check: str


_YOUNG, _OLDER = "Made at most {new_or_used[warn_over_age_days]} days ago", "Older"
_SEALED = "the seal was whole when it was opened (you saw it, or a photo shows it)"

SIGNS = {
    "gpu_rows": Sign("gpu", "Repaired memory rows", "0", "1 or more", "Run: nvidia-smi -q -d ROW_REMAPPER"),
    "gpu_errors": Sign(
        "gpu", "Memory errors", "0", "Any that was not corrected, or more than {gpu[warn_over_corrected_errors]} corrected",
        "Run: nvidia-smi -q -d ECC, and read the Aggregate part."),
    "gpu_box": Sign("gpu", "Sealed box", _SEALED, "the box was open before, or nobody can show it",
                    "Ask for the box and the unboxing photo."),
    "gpu_look": Sign(
        "gpu", "Contacts and power socket", "clean gold with at most one line from the build, clean black socket",
        "many lines, dust in the fans, marks on the screws, brown or melted plastic",
        "Switch the PC off. Look at the fans, the screws and the power plug with a light. "
        "To see the gold contacts, ask the seller to take the card out."),
    "ssd_hours": Sign("ssd", "Time switched on", "At most {new_or_used[warn_over_hours]} hours",
                      "Over {new_or_used[fail_over_hours]} hours", "Run: sudo smartctl -A /dev/nvme0, line Power On Hours."),
    "ssd_data": Sign(
        "ssd", "Data written and read", "At most {ssd[warn_over_data_tb]} TB, {ssd[warn_over_worn_percent]}% worn",
        "Over {ssd[fail_over_data_tb]} TB, or more than {ssd[fail_over_worn_percent]}% worn",
        "Same command, lines Data Units Written, Data Units Read and Percentage Used."),
    "ssd_fit": Sign(
        "ssd", "Counters fit together", "Yes", "More than {ssd[warn_over_starts]} starts and also more starts than hours, "
        "or an old test with more hours than the counter",
        "Run: sudo smartctl -a /dev/nvme0. Compare Power Cycles and the self-test log with the hours."),
    "ssd_faults": Sign("ssd", "Faults and power cuts", "0 faults, at most {ssd[warn_over_power_cuts]} power cuts",
                       "Any fault, or many power cuts", "Same command, lines Media Errors and Unsafe Shutdowns."),
    "cpu_date": Sign("cpu", "Date code", _YOUNG, _OLDER,
                     "Read the 4 digits before the letters on the metal top, for example 2541. The cooler hides it, so use a photo."),
    "cpu_box": Sign("cpu", "Sealed box", _SEALED, "the box was open before, there is no box, or a photo shows old paste or scratches",
                    "Ask for the box and the photo from the build. A tray CPU has no box: get the warranty in writing."),
    "mb_start": Sign("motherboard", "Old drives in its start list", "Only drives inside this PC", "Drives that are not here",
                     "Run: efibootmgr -v, and read the lines with HD("),
    "mb_time": Sign("motherboard", "Powered-on time (TPM)", "At most {new_or_used[warn_over_hours]} hours", "Many days",
                    "Run: sudo tpm2_readclock. Divide the number after clock by 3600000 to get hours."),
    "mb_made": Sign("motherboard", "Date made", _YOUNG, _OLDER, "Read the 4 digits after SN in the serial number: year and week."),
    "mb_look": Sign("motherboard", "Screw holes, slots and sockets", "clean, no scratches, no dust",
                    "worn rings around the holes, dust in the slots, scratches, bent parts",
                    "Switch the PC off. Look at the screw holes and the empty slots with a light."),
    "ram_made": Sign("ram", "Date made", _YOUNG + ", both about the same", "Older, or two very different dates",
                     "Look for a date or a week on the sticker of each stick."),
    "ram_look": Sign("ram", "Gold contacts", "clean gold with at most one thin line from the build", "many lines, dull spots, dust",
                     "Switch the PC off. Ask the seller to take out one stick, and use a light."),
    "psu_look": Sign("psu", "Sockets and fan", "no marks on the sockets, no dust in the fan",
                     "scratched sockets, dust in the fan, scratches near the screws", "Look at the back of the PC with a light."),
    "cooler_look": Sign("cooler", "Radiator and fans", "straight clean fins, no dust",
                        "dust between the fins, bent fins, old paste at the edge",
                        "Look at the radiator and at the edge of the CPU block with a light."),
    "case_look": Sign("case", "Panels and screws", "no scratches, all screws there, film still on a panel",
                      "scratches, missing or worn screws", "Look at every side of the case."),
    "ups_made": Sign("ups", "Date made", _YOUNG, _OLDER, "Characters 3 to 6 of the serial number, for example 2620 in 9S2620. "
                                                         "One more S in front? Leave it out first."),
    "ups_log": Sign("ups", "Its own event log", "empty, or only a few events from the setup", "full: {ups[full_log_events]} events",
                    "{ups[event_log_steps]} Do this before the battery test."),
    "ups_look": Sign("ups", "Outside", "no dust, no scratches", "dust in the openings, scratches, used screws",
                     "Look at the front, the back and the sockets."),
}


def sign_text(order, template):
    """A text of a sign, with the values of the order file. An entry can be empty."""
    return template.format(**order).strip()
