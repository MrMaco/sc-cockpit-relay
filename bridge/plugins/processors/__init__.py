"""Processor plugins: they work out what the panel, Companion and the links show, from the telemetry,
the game data and the data kinds the sources offer (bridge/plugins/catalogue.py). They read only their
own cache besides.

Every package in this folder is one plugin (bridge/plugins/__init__.py: known()).
"""
from .. import private_folder

__path__.extend(private_folder("processors"))           # and the ones of your own (private/plugins/processors/)
