"""Private macOS practice service. Only Book and public tickers can affect its own ledger."""
from contextlib import asynccontextmanager
import hmac
import os
from pathlib import Path
import secrets
import stat
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictInt, StrictStr

from .api import Command, Entry, Ticket
from .desktop_paper import DesktopPaperBook
from .market import PublicMarket
from .policy import Rejected

ACCOUNT = 'desktop-paper'
RUNTIME = Path.home() / 'Library/Application Support/SpikeDesktop/Paper'
PORT = 8917
ProtectionPrice = Annotated[str, Field(max_length=32)]


class PaperProtectionChange(BaseModel):
    model_config = ConfigDict(extra='forbid')

    request_id: str = Field(min_length=16, max_length=80)
    symbol: str = Field(pattern=r'^[A-Z0-9]{1,40}-USDT-SWAP$')
    protection_revision: str = Field(min_length=1, max_length=100)
    stop: Optional[ProtectionPrice] = None
    take_profits: Optional[list[Optional[ProtectionPrice]]] = Field(default=None, max_length=8)
    confirmed_live: StrictBool = False


class PaperQuantityClose(BaseModel):
    model_config = ConfigDict(extra='forbid')

    request_id: str = Field(min_length=16, max_length=80)
    symbol: str = Field(pattern=r'^[A-Z0-9]{1,40}-USDT-SWAP$')
    protection_revision: str = Field(min_length=1, max_length=100)
    quantity: StrictStr = Field(min_length=1, max_length=32,
        pattern=r'^(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$')
    confirmed_live: StrictBool


class PaperPendingAmend(BaseModel):
    model_config = ConfigDict(extra='forbid')

    request_id: StrictStr = Field(min_length=16, max_length=80)
    symbol: StrictStr = Field(pattern=r'^[A-Z0-9]{1,40}-USDT-SWAP$')
    revision: StrictStr = Field(min_length=1, max_length=100)
    target: Literal['entry', 'stop', 'tier']
    tier_index: Optional[StrictInt] = Field(default=None, ge=0, le=7)
    price: StrictStr = Field(min_length=1, max_length=32,
        pattern=r'^(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)$')
    confirmed_live: StrictBool = False


def create_paper_app(book: DesktopPaperBook, token: str, market_enabled=True):
    if len(token) < 32 or not token.isascii():
        raise ValueError('Invalid desktop practice token')
    if type(book) is not DesktopPaperBook:
        raise TypeError('Only the isolated paper ledger is supported')
    feed = PublicMarket(book)

    @asynccontextmanager
    async def lifespan(_):
        if market_enabled:
            feed.start()
        try:
            yield
        finally:
            if market_enabled:
                feed.stop()

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)

    def authorize(request: Request, authorization: str = Header(''), x_spike_account: str = Header('')):
        if not hmac.compare_digest(authorization.encode(), ('Bearer ' + token).encode()):
            raise HTTPException(401, '模拟账户授权无效')
        if x_spike_account != ACCOUNT:
            raise HTTPException(403, '仅允许桌面模拟账户')
        if (not request.client or request.client.host not in ('127.0.0.1', '::1', 'testclient')
                or any(h in request.headers for h in ('forwarded', 'x-forwarded-for', 'cf-connecting-ip', 'origin'))):
            raise HTTPException(403, '模拟服务仅接受本机客户端')

    # A distinct route prefix also prevents a paper payload reaching a real route
    # if a service is accidentally bound to the wrong port.
    router = APIRouter(prefix='/paper/v1', dependencies=[Depends(authorize)])

    @app.exception_handler(RequestValidationError)
    async def invalid_request(_, __):
        return JSONResponse({'detail': '请核对模拟委托字段'}, status_code=422)

    @app.exception_handler(Rejected)
    async def rejected(_, error):
        return JSONResponse({'detail': str(error)}, status_code=409)

    @router.get('/state')
    def state(entry_symbol: str = Query(pattern=r'^[A-Z0-9]{1,40}-USDT-SWAP$')):
        return book.desktop_snapshot(entry_symbol)

    @router.get('/history')
    def history(limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0)):
        return book.history(limit=limit, offset=offset)

    @router.post('/auto-stop')
    def auto_stop(body: Ticket):
        return book.auto_stop(body.model_dump())

    @router.post('/preview')
    def preview(body: Ticket):
        return book.preview(body.model_dump())

    @router.post('/order-requests')
    def submit(body: Entry):
        if body.confirmed_live or not body.preview_id:
            raise Rejected('模拟下单需要有效的模拟预览，不能携带实盘确认')
        return book.enter(body.request_id, body.ticket.model_dump(), body.policy_revision, body.preview_id)

    @router.get('/order-requests/{key}')
    def status(key: str):
        return book.request_status(key)

    @router.post('/order-requests/{key}/abandon-unreceived')
    def fence(key: str):
        return book.request_status(key, fence_missing=True)

    @router.post('/positions/{identity}/close')
    def close(identity: str, body: Command):
        if body.confirmed_live:
            raise Rejected('模拟平仓不能携带实盘确认')
        return book.close(body.request_id, identity)

    @router.post('/positions/{identity}/close-quantity')
    def close_quantity(identity: str, body: PaperQuantityClose):
        if body.confirmed_live:
            raise Rejected('模拟平仓不能携带实盘确认')
        return book.close_quantity(body.request_id, identity, body.symbol,
            body.protection_revision, body.quantity)

    @router.post('/positions/{identity}/protection')
    def change_protection(identity: str, body: PaperProtectionChange):
        if body.confirmed_live:
            raise Rejected('模拟保护修改不能携带实盘确认')
        selected = int(body.stop is not None) + sum(value is not None
            for value in body.take_profits or [])
        if selected != 1:
            raise Rejected('每次只能修改一个止损或止盈价格')
        return book.change_protection(body.request_id, identity, body.stop, body.take_profits,
            protection_revision=body.protection_revision, symbol=body.symbol)

    @router.post('/orders/{identity}/cancel')
    def cancel(identity: str, body: Command):
        if body.confirmed_live:
            raise Rejected('模拟撤单不能携带实盘确认')
        return book.cancel(body.request_id, identity)

    @router.post('/orders/{identity}/amend')
    def amend(identity: str, body: PaperPendingAmend):
        if body.confirmed_live:
            raise Rejected('模拟改单不能携带实盘确认')
        return book.amend_pending(body.request_id, identity, body.symbol, body.revision,
            body.target, body.price, body.tier_index)

    app.include_router(router)
    return app


def private_runtime(directory):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if directory.is_symlink() or stat.S_IMODE(directory.stat().st_mode) & 0o077:
        raise ValueError('Unsafe practice runtime permissions')
    token_file = directory / 'access-token'
    if not token_file.exists():
        with open(token_file, 'x', encoding='ascii', opener=lambda name, flags: os.open(name, flags, 0o600)) as output:
            output.write(secrets.token_urlsafe(36) + '\n')
    if token_file.is_symlink() or stat.S_IMODE(token_file.stat().st_mode) & 0o077:
        raise ValueError('Unsafe practice token permissions')
    return token_file.read_text(encoding='ascii').strip()


def main():
    import fcntl
    import uvicorn

    os.umask(0o077)
    token = private_runtime(RUNTIME)
    with (RUNTIME / 'service.lock').open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        app = create_paper_app(DesktopPaperBook(RUNTIME / 'ledger.sqlite3'), token)
        uvicorn.run(app, host='127.0.0.1', port=PORT, proxy_headers=False, access_log=False)


if __name__ == '__main__':
    main()
