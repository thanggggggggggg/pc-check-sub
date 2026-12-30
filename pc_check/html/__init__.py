"""HTML functions for the page and for the saved result.

    tag("p", "Text from <anywhere>", class_="lead")     ->  <p class="lead">Text from &lt;anywhere&gt;</p>

tag() escapes every text that is not Html. So a text from a part, a file or the user never becomes HTML.
"""
import base64
import hashlib
import html
import pathlib

FOLDER = pathlib.Path(__file__).resolve().parent
EMPTY_TAGS = ("meta", "link", "input", "br", "img")     # they have no end
SERIAL_LINE = "S/N"


class Html(str):
    """A text that is HTML already. Only the functions of this file make it from other texts."""

    __slots__ = ()


def escape(text):
    return text if isinstance(text, Html) else Html(html.escape(str(text)))


def join(*parts):
    """Several parts, one after the other. A part that is None or "" is left out."""
    return Html("".join(escape(part) for part in parts if part))


def tag(name, /, *content, **attributes):
    """An element. class_ becomes class, and aria_label becomes aria-label. True: only the name. None or False: left out."""
    words = [name]
    for key, value in attributes.items():
        key = key.rstrip("_").replace("_", "-")
        if value is True:
            words.append(key)
        elif value is not None and value is not False:
            words.append('%s="%s"' % (key, html.escape(str(value))))
    start = "<%s>" % " ".join(words)
    return Html(start if name in EMPTY_TAGS else "%s%s</%s>" % (start, join(*content), name))


def sentence(text):
    """clean gold -> Clean gold."""
    text = text.strip()
    return text[:1].upper() + text[1:] + ("" if text.endswith((".", "!", "?")) or not text else ".")


def lead(*content):
    return tag("p", *content, class_="lead")


def row(*content):
    return tag("div", *content, class_="row")


def note(*content, bad=False, **attributes):
    """White paper with a wide edge: brown for "read this", red for "this failed"."""
    return tag("div", *content, class_="note bad" if bad else "note", **attributes)


def outside_link(address, text):
    """A link to a maker. It opens in a new tab, and does not tell the other site where the user came from."""
    return tag("a", text, href=address, target="_blank", rel="noopener noreferrer")


def box_label(brand, lines):
    """The drawing of a label on a box. The line with the serial number has the marker."""
    return tag("div", tag("b", brand), *(tag("span", line, class_="sn" if line.startswith(SERIAL_LINE) else None) for line in lines),
               class_="label", role="img", aria_label="Drawing of the label: %s. The line %s is marked." % (", ".join((brand, *lines)), SERIAL_LINE))


# ------------------------------------------------------------ A whole page, which loads nothing

def own_file(path):
    """The text of a style or script file of the app, to put it into a page."""
    return Html(pathlib.Path(path).read_text(encoding="utf-8"))


def fingerprint(text):
    """What a page says about its own style or script, so the browser takes no other one."""
    return "'sha256-%s'" % base64.b64encode(hashlib.sha256(text.encode("utf-8")).digest()).decode("ascii")


def document(title, body, styles, script=None, refresh=None, refresh_without_script=None, rules=None):
    """'styles' and 'script' come from own_file(). 'refresh': the browser loads the page again after so many seconds.

    With 'refresh_without_script', only a browser that runs no script does it. 'rules' say what the browser may load, for a page
    that is a file: no server sends them with it.
    """
    again = tag("meta", http_equiv="refresh", content=refresh or refresh_without_script)
    return Html("<!DOCTYPE html>\n") + tag(
        "html",
        tag("head", tag("meta", charset="utf-8"), tag("meta", http_equiv="Content-Security-Policy", content=rules) if rules else None,
            tag("meta", name="viewport", content="width=device-width, initial-scale=1"),
            again if refresh else tag("noscript", again) if refresh_without_script else None,
            tag("title", title), tag("style", styles)),
        tag("body", body, tag("script", script) if script else None), lang="en")
