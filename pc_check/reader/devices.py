"""Asks two devices about themselves: the SSD for its own logs, and the security chip (TPM) for its clock.

Both questions only read. The SSD gets only the command "Get Log Page", the TPM gets only TPM2_ReadClock.
"""
import ctypes
import fcntl
import os
import struct

from .computer import NotReadable, TookTooLong
from .system import as_text, nvme_names

ADMIN_COMMAND = 0xC0484E41      # NVME_IOCTL_ADMIN_CMD
GET_LOG_PAGE = 2
HEALTH_PAGE, HEALTH_BYTES = 2, 512
TEST_PAGE, TEST_BYTES = 6, 564
READ_CLOCK = struct.pack(">HII", 0x8001, 10, 0x181)     # TPM2_ReadClock
LONGEST_TPM_ANSWER = 4096


def _log(computer, name, page, size):
    """One log of an SSD, or None."""
    answer = ctypes.create_string_buffer(size)
    command = bytearray(struct.pack(        # struct nvme_admin_cmd. The size is in it twice.
        "=BBHIIIQQ10I", GET_LOG_PAGE, 0, 0, 0xFFFFFFFF, 0, 0, 0, ctypes.addressof(answer),
        0, size, ((size // 4 - 1) << 16) | page, 0, 0, 0, 0, 0, 0, 0))
    try:
        with open(computer.path("dev/" + name), "rb", buffering=0) as device:
            return answer.raw if fcntl.ioctl(device, ADMIN_COMMAND, command) == 0 else None
    except OSError:
        return None


def ssd_health(computer):
    """The counters of each NVMe drive. If the drive does not answer directly, smartctl can perhaps ask it."""
    return {name: _health(computer, name) for name in nvme_names(computer)}


def _health(computer, name):
    log = _log(computer, name, HEALTH_PAGE, HEALTH_BYTES)
    if log is not None:
        return {"log": as_text(log)}
    try:
        text = computer.run("smartctl", "-j", "-A", "/dev/" + name)
    except TookTooLong:
        text = None     # another drive can still answer
    return {"smartctl": text} if text else None


def ssd_test_log(computer):
    return {name: as_text(_log(computer, name, TEST_PAGE, TEST_BYTES)) for name in nvme_names(computer)}


def tpm_clock(computer):
    for name in ("tpmrm0", "tpm0"):
        try:
            device = os.open(computer.path("dev/" + name), os.O_RDWR)       # it answers only after a command
        except OSError:
            continue
        try:
            os.write(device, READ_CLOCK)
            answer = os.read(device, LONGEST_TPM_ANSWER)
            if answer:
                return as_text(answer)
        except OSError:
            pass
        finally:
            os.close(device)
    raise NotReadable("The security chip (TPM) is off, not there, or needs full rights")
