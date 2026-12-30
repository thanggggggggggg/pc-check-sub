"""The page: screens, buttons, and the web server. It shows what the session returns, and decides no status.

    app = App(order, command)       # app.py: which screen comes now, and what each button does
    server = Server(app)            # server.py: only this PC, and only with the secret in the address
    server.start()
    app.start_reading(open_session)
    server.ended.wait()             # until the user presses Stop
"""
from pc_check.page.app import App
from pc_check.page.server import Server

__all__ = ["App", "Server"]
