import json
import shutil
import subprocess

import pytest

from yoyo.research_workspace.spike_goal import mac_smt_anchor as m


def test_exact_and_nearby_anchors_and_equal_low_ties():
    bars = {i*3600:low for i,low in enumerate([1,3,3,4,4,4,4])}
    assert m.window(bars,10800)==(3,[3600,7200])
    assert m.window(bars,10799)==(1,[0])
    assert m.window({},10000)==(None,[])


def bar(t,low,high,close):
    return dict(time=t,low=low,high=high,close=close)


@pytest.mark.skipif(not shutil.which("swiftc"),reason="Needs Swift")
def test_native_swing_and_smt_do_not_consume_future_or_open_bars(tmp_path):
    bars = [bar(i*900,lo,hi,cl) for i,(lo,hi,cl) in enumerate(
            [(100,102,101),(101,104,103),(103,106,104),(102,104,103),(103,105,104),(104,108,107)])]
    q = dict(symbol="ETH-USDT-SWAP",bars=bars,step=900,signal=5400,benchmark=[bar(0,20,21,21)])
    later = dict(q,bars=bars+[bar(5400,30,300,90)],benchmark=q["benchmark"]+[bar(3600,1,100,30)])
    payload = [q,later,dict(q,symbol=m.BTC)]
    native = json.loads(subprocess.check_output([m.build(tmp_path)],input=json.dumps(payload).encode()))
    assert native[0]==native[1] and native[0]["shared"] and not native[2]["smt"]
    for i,score in ((0,83),(2,68)):
        proof = m.verify(payload[i],dict(close=107,score=score,stop=102*.9985),native[i])
        assert proof["higher"]==2700
    with pytest.raises(AssertionError):
        m.verify(q,dict(close=107,score=83,stop=103),native[0])
