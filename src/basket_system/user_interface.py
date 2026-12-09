"""Command-line menu (presentation layer). Only talks to the service classes."""
from __future__ import annotations


class UserInterface:
    def __init__(self, app) -> None:
        self.app = app

    def run(self) -> None:
        raise NotImplementedError("TODO: menu loop with input validation")
