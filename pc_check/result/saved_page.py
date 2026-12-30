"""The saved page: the result as one file that opens without internet and without the app. It has no script and no button."""
from pc_check.html import FOLDER, document, fingerprint, join, own_file, tag
from pc_check.result import parts
from pc_check.result.words import PRACTICE

STYLES = own_file(FOLDER / "pc-check.css")
# The file loads nothing, runs nothing and sends nothing.
RULES = "default-src 'none'; style-src %s; form-action 'none'; base-uri 'none'" % fingerprint(STYLES)
ABOUT = "PC check of %s. This file opens without internet. Only the links to the makers need it."


def saved_page(view, when, practice):
    """'when' is the date and the time of the save."""
    points = view.state.points
    return document("PC check %s: %s" % (when[:10], view.state.verdict), join(
        tag("div", PRACTICE, class_="practice") if practice else None,
        tag("main", parts.panel(view, tag("h1", view.state.verdict), points, "", tag("p", ABOUT % when, class_="soft")),
            parts.seller_list(view, points), parts.papers_to_keep(view.order), parts.every_part(view), parts.whole_pc(view),
            parts.check_yourself(view, practice), parts.meaning())), STYLES, rules=RULES)
