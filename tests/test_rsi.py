"""The plugin rsi: your org from your public citizen page."""
from bridge.plugins.sources.rsi import parse

PAGE = '''<div class="main-org right-col visibility-V"><div class="inner">
<a href="/orgs/TESTORG"><img src="x"></a>
<p class="entry"><a href="/orgs/TESTORG" class="value">Test &amp; Org</a></p>
<p class="entry"><span class="label">Spectrum Identification (SID)</span> <strong class="value">TESTORG</strong></p>
<p class="entry"><span class="label">Organization rank</span> <strong class="value">Pilot</strong></p></div></div>'''


def test_rsi_reads_the_main_org_and_respects_a_hidden_one():
    assert parse(PAGE) == {"sid": "TESTORG", "name": "Test & Org", "rank": "Pilot"}
    assert parse(PAGE.replace("visibility-V", "visibility-R")) == {}
    assert parse("<html>no org</html>") == {}
