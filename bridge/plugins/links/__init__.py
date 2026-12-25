"""Link plugins: they send things out of this PC (Companion, the panel on other screens). A link only sends; what it may send, you switch on (share:).

Every package in this folder is one plugin (bridge/plugins/__init__.py: known()).
"""
from .. import private_folder

__path__.extend(private_folder("links"))           # and the ones of your own (private/plugins/links/)
