"""Tool plugins: helpers that stand on their own (key binding backups, the panel windows).

Every package in this folder is one plugin (bridge/plugins/__init__.py: known()).
"""
from .. import private_folder

__path__.extend(private_folder("tools"))           # and the ones of your own (private/plugins/tools/)
