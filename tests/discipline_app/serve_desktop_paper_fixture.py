"""Disposable, fixed-price paper ledger for the native Mac account-switching flow."""
from pathlib import Path
from tempfile import TemporaryDirectory
import threading
import time

import uvicorn

from yoyo.discipline_app.desktop_paper import DesktopPaperBook
from yoyo.discipline_app.desktop_paper_api import create_paper_app


def main():
    with TemporaryDirectory() as directory:
        book = DesktopPaperBook(Path(directory) / 'disposable.sqlite3')
        instruments = {f'{asset}-USDT-SWAP': dict(symbol=f'{asset}-USDT-SWAP', coin=asset, step='.01',
                       minimum='.01', tick='.01', contract_value='.01', max_leverage=100, tradable=True)
                       for asset in ('BTC', 'ETH', 'SOL', 'DOGE', 'PEPE', 'SUI', 'XRP', 'ADA', 'AVAX')}
        stopped = threading.Event()

        def update():
            while not stopped.is_set():
                book.update_market(instruments, {s: dict(last='100', bid='100', ask='100', time=time.time())
                                                 for s in instruments})
                stopped.wait(2)

        app = create_paper_app(book, 'fixture-paper-unauthorized-for-live-123456', market_enabled=False)
        worker = threading.Thread(target=update, daemon=True)
        worker.start()
        try:
            uvicorn.run(app, host='127.0.0.1', port=8918, access_log=False, proxy_headers=False)
        finally:
            stopped.set()
            worker.join(3)


if __name__ == '__main__':
    main()
