"""Source plugins: they read something outside the relay (Game.log, a web page, a file you pick, a
device) and hand it on as records of a data kind (bridge/plugins/catalogue.py). A source keeps nothing of
its own.

Every package in this folder is one plugin (bridge/plugins/__init__.py: known()).
"""
from .. import private_folder

__path__.extend(private_folder("sources"))           # and the ones of your own (private/plugins/sources/)
