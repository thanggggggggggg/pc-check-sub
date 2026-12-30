"""Reads the temperature of the CPU."""
from .computer import NotReadable

SENSORS = "sys/class/hwmon"


def cpu_temperature(computer):
    """Thousandths of a degree, as the first AMD sensor gives it."""
    for name in computer.names(SENSORS):
        if computer.text("%s/%s/name" % (SENSORS, name)) == "k10temp":
            value = computer.text("%s/%s/temp1_input" % (SENSORS, name))
            if value is None:
                raise NotReadable("The temperature sensor of the CPU gives no value")
            return value
    raise NotReadable("Linux shows no temperature sensor (k10temp) of the CPU")


def cpu_temperature_or_none(computer):
    try:
        return cpu_temperature(computer)
    except NotReadable:
        return None
