from yoyo.research_workspace.spike_goal import mac_eth_week as e


def test_exclusion_follows_the_parent_signal_and_ignores_control_clock():
    start = e.pace.week_window(e.o.millis(e.WEEK)+e.p.DAY)["start"]
    def ticket(key,signal,symbol=e.SYMBOL,draw=0):
        return dict(event=key,time=signal+e.o.FIVE,symbol=symbol,draw=draw)
    assert e.omitted([ticket("before",start-e.o.FIVE),ticket("first",start),
                      ticket("before",start,draw=1),ticket("btc",start,"BTC-USDT-SWAP"),
                      ticket("first",start-e.p.DAY,draw=2)])=={"first"}


def test_price_landmarks_ignore_entry_high_and_post_exit_close():
    import pandas as pd
    frame = pd.DataFrame(dict(high=[12,11,10,12],close=[12,9,10,12]),
                         index=pd.to_datetime([i*e.o.FIVE for i in range(4)],unit="ms",utc=True))
    assert e.levels(frame,0,2*e.o.FIVE,dict(level=11))["level"]==dict(price=11,high=e.o.FIVE,close=None)
