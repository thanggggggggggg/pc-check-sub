"""How a person checks the model and the serial number of each part without this app. The steps are the ones of the old tool."""

RUN = "Run: "       # the rest of such a step is a command
ON_THE_BOX = "Compare it with S/N on the box."

# {gpu[power_watts]} is an entry of the order file.
MODEL_STEPS = {
    "gpu": (RUN + "nvidia-smi", "Read the card name and the {gpu[power_watts]}W limit."),
    "ssd": (RUN + "lsblk -d -o MODEL,SIZE",),
    "cpu": (RUN + "lscpu", "Read Model name."),
    "motherboard": (RUN + "sudo dmidecode -t baseboard",),
    "ram": (RUN + "sudo dmidecode -t memory", "Compare Part Number with your quotation."),
    "psu": ("Read the label on the side of the PSU.",),
    "cooler": ("Read the name on the cooler or its box.",),
    "case": ("Compare the case with the picture on its box.",),
    "ups": ("Read the label. It must show {ups[model_name]}.",),
}
SERIAL_STEPS = {
    "gpu": (RUN + "nvidia-smi -q", "Find Serial Number.", ON_THE_BOX),
    "ssd": (RUN + "lsblk -d -o MODEL,SERIAL", ON_THE_BOX, "The box may leave out the last character."),
    "cpu": ("Look at the metal top of the CPU before the cooler goes on, or at a photo of it.", ON_THE_BOX),
    "motherboard": (RUN + "sudo dmidecode -s baseboard-serial-number",
                    "Switch the PC off and find the small white barcode label on the board.", "Compare both with S/N on the box."),
    "ram": ("Switch the PC off and read the sticker on each stick.", "Compare each one with S/N on its own package."),
    "psu": ("Find S/N on the metal side of the PSU.", ON_THE_BOX),
    "cooler": ("Look for a sticker with S/N on the cooler.", ON_THE_BOX),
    "case": ("Look for a sticker with S/N on the case.", ON_THE_BOX),
    "ups": ("Find S/N on the top or back of the UPS.", ON_THE_BOX),
}


def model_steps(order, part):
    return [step.format(**order) for step in MODEL_STEPS[part]]


def serial_steps(part):
    return SERIAL_STEPS[part]
