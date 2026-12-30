"""The result: what the page and the two saved files show. It changes no answer and decides no status.

    words.py        the words for a status, the verdict and what is still open
    tables.py       what the two tables say
    by_hand.py      how a person checks a part without this app
    parts.py        the parts of the result as HTML, for the page and the saved page
    saved_page.py   result.html
    report.py       result.txt
    files.py        when both are saved, and what the page says about them
"""
from pc_check.result.files import ResultFiles

__all__ = ["ResultFiles"]
