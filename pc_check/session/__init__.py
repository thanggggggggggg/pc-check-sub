"""The session: one whole check of one PC. It asks, remembers, measures, and runs the heat test.

    session = Session(order, pc, folder, listed, load_programs)     # measures the parts first
    if session.state().start.must_choose:                           # there is a saved check of this PC
        session.continue_check()                                    # or session.start_again()
    question = session.state().current
    reply = session.answer(question.name, "yes", question.text)     # reply.refused says why it does not fit
"""
from pc_check.session.heat_run import Clock
from pc_check.session.reader_link import COMMAND, ReaderGone, ReaderLink
from pc_check.session.session import Session
from pc_check.session.simulated_pc import SimulatedPC
from pc_check.session.views import HeatState, Reply, Start, State

__all__ = ["COMMAND", "Clock", "HeatState", "ReaderGone", "ReaderLink", "Reply", "Session", "SimulatedPC", "Start", "State"]
