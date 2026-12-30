"""Saves files so that a stop never leaves half a file, and a link is never followed."""
import contextlib
import os
import pathlib


def save_file(path, text):
    """Write the file under another name, then rename it. Return "", or the reason why it is not saved."""
    path = pathlib.Path(path)
    part = path.with_name(path.name + ".tmp")
    try:
        if path.is_symlink():
            return "%s is not saved, because it is a link to another place. Remove the link" % path.name
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        part.unlink(missing_ok=True)
        # The files hold serial numbers, so only this user can read them.
        with os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as file:
            file.write(text.encode("utf-8", "replace"))
            file.flush()
            os.fsync(file.fileno())
        os.replace(part, path)
    except OSError as error:
        with contextlib.suppress(OSError):
            part.unlink(missing_ok=True)
        return "%s cannot be saved in the folder %s: %s" % (path.name, path.parent, error.strerror or "the disk gives an error")
    return ""


def free_name(folder, start, end):
    """A name in this folder that no file has yet."""
    names = (start + (end if number == 1 else "-%d%s" % (number, end)) for number in range(1, 100000))
    return next(path for path in (pathlib.Path(folder, name) for name in names) if not os.path.lexists(path))


def can_write(folder):
    """Can files be saved here? The folder itself may not be there yet."""
    folder = pathlib.Path(folder).absolute()
    there = next(place for place in (folder, *folder.parents) if os.path.exists(place))
    return there.is_dir() and os.access(there, os.W_OK | os.X_OK)
