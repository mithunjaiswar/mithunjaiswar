from datetime import date as Date, datetime
from decimal import Decimal

from sqlalchemy import JSON, BigInteger, ForeignKey, Index, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column as col

from .db import Base, Money, utcnow


# ---------- shared market data (no personal information) ----------
class Price(Base):
    __tablename__ = "prices"
    symbol: Mapped[str] = col(String(40), primary_key=True)
    date: Mapped[Date] = col(primary_key=True)
    open: Mapped[float]
    high: Mapped[float]
    low: Mapped[float]
    close: Mapped[float]
    prev_close: Mapped[float | None]
    volume: Mapped[int] = col(BigInteger)
    turnover: Mapped[float]           # rupees
    trades: Mapped[int | None]
    deliv_pct: Mapped[float | None]
    __table_args__ = (Index("ix_prices_date", "date"),)


class IndexPrice(Base):
    __tablename__ = "index_prices"
    name: Mapped[str] = col(String(80), primary_key=True)
    date: Mapped[Date] = col(primary_key=True)
    open: Mapped[float | None]
    high: Mapped[float | None]
    low: Mapped[float | None]
    close: Mapped[float]
    volume: Mapped[float | None]
    turnover: Mapped[float | None]
    pe: Mapped[float | None]
    pb: Mapped[float | None]
    div_yield: Mapped[float | None]


class Instrument(Base):
    __tablename__ = "instruments"
    symbol: Mapped[str] = col(String(40), primary_key=True)
    name: Mapped[str] = col(String(200))
    isin: Mapped[str | None] = col(String(20), index=True)
    industry: Mapped[str | None] = col(String(80))
    listing_date: Mapped[Date | None]
    face_value: Mapped[float | None]
    mcap: Mapped[float | None]
    nifty500: Mapped[bool] = col(default=False)
    active: Mapped[bool] = col(default=True)


class SymbolChange(Base):
    __tablename__ = "symbol_changes"
    old: Mapped[str] = col(String(40), primary_key=True)
    new: Mapped[str] = col(String(40), primary_key=True)
    date: Mapped[Date]


class CorpAction(Base):
    __tablename__ = "corp_actions"
    symbol: Mapped[str] = col(String(40), primary_key=True)
    ex_date: Mapped[Date] = col(primary_key=True)
    purpose: Mapped[str] = col(String(200), primary_key=True)
    kind: Mapped[str] = col(String(20))              # split|bonus|dividend|rights|other
    factor: Mapped[float | None]                     # multiply older prices by this
    amount: Mapped[float | None]                     # rupees per share for dividends


class MarketEvent(Base):
    __tablename__ = "market_events"
    id: Mapped[int] = col(primary_key=True)
    symbol: Mapped[str | None] = col(String(40), index=True)
    date: Mapped[Date] = col(index=True)
    kind: Mapped[str] = col(String(30))
    title: Mapped[str] = col(String(400))
    source: Mapped[str] = col(String(200))
    __table_args__ = (UniqueConstraint("symbol", "date", "kind", "title"),)


class News(Base):
    __tablename__ = "news"
    id: Mapped[int] = col(primary_key=True)
    key: Mapped[str] = col(String(64), unique=True)
    source: Mapped[str] = col(String(60), index=True)
    official: Mapped[bool] = col(default=False)
    headline: Mapped[str] = col(String(600))
    body: Mapped[str] = col(Text, default="")
    link: Mapped[str] = col(String(800), default="")
    symbol: Mapped[str | None] = col(String(40), index=True)
    published_at: Mapped[datetime] = col(index=True)   # IST, naive
    fetched_at: Mapped[datetime] = col(default=utcnow)
    category: Mapped[str] = col(String(40), index=True)
    sentiment: Mapped[str] = col(String(12))
    importance: Mapped[int] = col(default=1)
    analysis: Mapped[dict] = col(JSON, default=dict)


class Fundamental(Base):
    __tablename__ = "fundamentals"
    symbol: Mapped[str] = col(String(40), primary_key=True)
    period: Mapped[str] = col(String(2), primary_key=True)     # A annual, Q quarter, P point value
    period_end: Mapped[Date] = col(primary_key=True)
    field: Mapped[str] = col(String(40), primary_key=True)
    value: Mapped[float]
    source: Mapped[str] = col(String(60))


class FoPrice(Base):
    """Daily row of the official F&O bhavcopy, kept only for contracts someone in this app traded."""
    __tablename__ = "fo_prices"
    contract: Mapped[str] = col(String(60), primary_key=True)
    date: Mapped[Date] = col(primary_key=True)
    underlying: Mapped[str] = col(String(40))
    expiry: Mapped[Date]
    strike: Mapped[float | None]
    opt: Mapped[str | None] = col(String(2))
    close: Mapped[float | None]
    settle: Mapped[float | None]
    spot: Mapped[float | None]
    oi: Mapped[float | None]
    lot: Mapped[int | None]


class Snapshot(Base):
    __tablename__ = "snapshots"
    symbol: Mapped[str] = col(String(40), primary_key=True)
    date: Mapped[Date]
    data: Mapped[dict] = col(JSON)


class KV(Base):
    __tablename__ = "kv"
    key: Mapped[str] = col(String(80), primary_key=True)
    value: Mapped[dict] = col(JSON)
    updated_at: Mapped[datetime] = col(default=utcnow, onupdate=utcnow)


class JobRun(Base):
    __tablename__ = "job_runs"
    id: Mapped[int] = col(primary_key=True)
    name: Mapped[str] = col(String(40), index=True)
    started: Mapped[datetime] = col(default=utcnow)
    finished: Mapped[datetime | None]
    status: Mapped[str] = col(String(12), default="running")
    detail: Mapped[str] = col(Text, default="")


class MFNav(Base):
    __tablename__ = "mf_navs"
    code: Mapped[str] = col(String(12), primary_key=True)
    isin: Mapped[str | None] = col(String(20), index=True)
    name: Mapped[str] = col(String(300))
    house: Mapped[str] = col(String(120))
    category: Mapped[str] = col(String(160))
    nav: Mapped[Decimal] = col(Money)
    date: Mapped[Date]


# ---------- identity ----------
class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = col(primary_key=True)
    email: Mapped[str] = col(String(200), unique=True)
    name: Mapped[str] = col(String(120))
    password: Mapped[str] = col(String(300))
    totp_secret: Mapped[str | None] = col(Text)        # encrypted
    totp_enabled: Mapped[bool] = col(default=False)
    totp_last: Mapped[int] = col(default=0)            # last accepted counter: blocks replay
    created_at: Mapped[datetime] = col(default=utcnow)


class Session(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = col(String(64), primary_key=True)
    id: Mapped[str] = col(String(16), unique=True)
    user_id: Mapped[int] = col(ForeignKey("users.id", ondelete="CASCADE"))
    device: Mapped[str] = col(String(300))
    ip: Mapped[str] = col(String(60))
    created_at: Mapped[datetime] = col(default=utcnow)
    last_seen: Mapped[datetime] = col(default=utcnow)


class Audit(Base):
    __tablename__ = "audit"
    id: Mapped[int] = col(primary_key=True)
    at: Mapped[datetime] = col(default=utcnow)
    user_id: Mapped[int | None]
    action: Mapped[str] = col(String(60))
    detail: Mapped[str] = col(String(400), default="")
    ip: Mapped[str] = col(String(60), default="")


# ---------- personal data: every row belongs to a user AND a space (real | demo) ----------
class Scoped:
    id: Mapped[int] = col(primary_key=True)
    user_id: Mapped[int] = col(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    space: Mapped[str] = col(String(5), index=True)
    created_at: Mapped[datetime] = col(default=utcnow)


class Trade(Scoped, Base):
    __tablename__ = "trades"
    symbol: Mapped[str] = col(String(40), index=True)
    isin: Mapped[str | None] = col(String(20))
    exchange: Mapped[str] = col(String(5), default="NSE")
    side: Mapped[str] = col(String(4))
    qty: Mapped[Decimal] = col(Money)
    price: Mapped[Decimal] = col(Money)
    date: Mapped[Date] = col(index=True)
    time: Mapped[str | None] = col(String(8))
    charges: Mapped[Decimal | None] = col(Money)       # None = not supplied, estimate is used and labelled
    brokerage: Mapped[Decimal | None] = col(Money)
    strategy: Mapped[str | None] = col(String(60))
    source: Mapped[str] = col(String(30), default="manual")
    dedupe: Mapped[str] = col(String(64))
    __table_args__ = (UniqueConstraint("user_id", "space", "dedupe"),)


class FoTrade(Scoped, Base):
    """Futures and options are kept apart from equity: different charges, expiry and risk."""
    __tablename__ = "fo_trades"
    contract: Mapped[str] = col(String(60), index=True)
    underlying: Mapped[str] = col(String(40))
    expiry: Mapped[Date]
    strike: Mapped[Decimal | None] = col(Money)
    opt: Mapped[str | None] = col(String(2))
    exchange: Mapped[str] = col(String(5), default="NSE")
    side: Mapped[str] = col(String(4))
    qty: Mapped[Decimal] = col(Money)
    price: Mapped[Decimal] = col(Money)
    date: Mapped[Date] = col(index=True)
    time: Mapped[str | None] = col(String(8))
    charges: Mapped[Decimal | None] = col(Money)
    order_id: Mapped[str | None] = col(String(40))
    source: Mapped[str] = col(String(30), default="import")
    dedupe: Mapped[str] = col(String(64))
    __table_args__ = (UniqueConstraint("user_id", "space", "dedupe"),)


class FundPortfolio(Scoped, Base):
    """One line of a fund's monthly portfolio disclosure, uploaded by the user."""
    __tablename__ = "fund_portfolios"
    fund: Mapped[str] = col(String(200), index=True)
    isin: Mapped[str] = col(String(20))
    name: Mapped[str] = col(String(200))
    industry: Mapped[str] = col(String(120), default="")
    pct: Mapped[Decimal] = col(Money)
    code: Mapped[str | None] = col(String(12))         # the matching AMFI scheme the user holds, if any


class PushSub(Base):
    """A browser that asked for push alerts. Belongs to a device, so it is not part of backups."""
    __tablename__ = "push_subs"
    id: Mapped[int] = col(primary_key=True)
    user_id: Mapped[int] = col(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = col(String(1000), unique=True)
    p256dh: Mapped[str] = col(String(200))
    auth: Mapped[str] = col(String(100))
    device: Mapped[str] = col(String(120), default="")
    created_at: Mapped[datetime] = col(default=utcnow)


class CashFlow(Scoped, Base):
    __tablename__ = "cash_flows"
    date: Mapped[Date]
    kind: Mapped[str] = col(String(12))                # deposit|withdrawal|dividend|charge
    amount: Mapped[Decimal] = col(Money)
    note: Mapped[str] = col(String(200), default="")


class BrokerHolding(Scoped, Base):
    """Holdings as reported by a broker or a holdings file: used to reconcile and as fallback."""
    __tablename__ = "broker_holdings"
    symbol: Mapped[str] = col(String(40))
    isin: Mapped[str | None] = col(String(20))
    qty: Mapped[Decimal] = col(Money)
    avg_price: Mapped[Decimal] = col(Money)
    source: Mapped[str] = col(String(30))
    as_of: Mapped[Date]
    __table_args__ = (UniqueConstraint("user_id", "space", "source", "symbol"),)


class MFHolding(Scoped, Base):
    __tablename__ = "mf_holdings"
    code: Mapped[str] = col(String(12))
    name: Mapped[str] = col(String(300))
    units: Mapped[Decimal] = col(Money)
    invested: Mapped[Decimal] = col(Money)
    folio: Mapped[str] = col(String(40), default="")


class FinanceItem(Scoped, Base):
    __tablename__ = "finance_items"
    kind: Mapped[str] = col(String(10))                # asset|liability
    category: Mapped[str] = col(String(30))
    name: Mapped[str] = col(String(120))
    amount: Mapped[Decimal] = col(Money)
    emi: Mapped[Decimal | None] = col(Money)
    rate: Mapped[Decimal | None] = col(Money)
    as_of: Mapped[Date]


class FinanceTxn(Scoped, Base):
    __tablename__ = "finance_txns"
    date: Mapped[Date]
    kind: Mapped[str] = col(String(10))                # income|expense|transfer
    category: Mapped[str] = col(String(40))
    amount: Mapped[Decimal] = col(Money)
    note: Mapped[str] = col(String(300), default="")
    essential: Mapped[bool] = col(default=False)
    dedupe: Mapped[str] = col(String(64))
    __table_args__ = (UniqueConstraint("user_id", "space", "dedupe"),)


class NetWorthPoint(Scoped, Base):
    __tablename__ = "net_worth_points"
    date: Mapped[Date]
    assets: Mapped[Decimal] = col(Money)
    liabilities: Mapped[Decimal] = col(Money)
    __table_args__ = (UniqueConstraint("user_id", "space", "date"),)


class Goal(Scoped, Base):
    __tablename__ = "goals"
    name: Mapped[str] = col(String(120))
    target: Mapped[Decimal] = col(Money)
    saved: Mapped[Decimal] = col(Money)
    target_date: Mapped[Date]


class Watch(Scoped, Base):
    __tablename__ = "watchlist"
    symbol: Mapped[str] = col(String(40))
    note: Mapped[str] = col(String(300), default="")
    __table_args__ = (UniqueConstraint("user_id", "space", "symbol"),)


class IpoEntry(Scoped, Base):
    __tablename__ = "ipo_entries"
    name: Mapped[str] = col(String(160))
    symbol: Mapped[str | None] = col(String(40))
    issue_price: Mapped[Decimal] = col(Money)
    qty_applied: Mapped[int]
    qty_allotted: Mapped[int | None]
    status: Mapped[str] = col(String(20), default="applied")
    applied_on: Mapped[Date]


class Alert(Scoped, Base):
    __tablename__ = "alerts"
    kind: Mapped[str] = col(String(30))
    symbol: Mapped[str | None] = col(String(40))
    threshold: Mapped[float | None]
    active: Mapped[bool] = col(default=True)
    last_key: Mapped[str] = col(String(80), default="")


class Notification(Scoped, Base):
    __tablename__ = "notifications"
    title: Mapped[str] = col(String(200))
    body: Mapped[str] = col(Text, default="")
    level: Mapped[str] = col(String(10), default="info")
    link: Mapped[str] = col(String(200), default="")
    read: Mapped[bool] = col(default=False)
    dedupe: Mapped[str] = col(String(120))
    __table_args__ = (UniqueConstraint("user_id", "space", "dedupe"),)


class Journal(Scoped, Base):
    __tablename__ = "journal"
    date: Mapped[Date]
    symbol: Mapped[str | None] = col(String(40))
    title: Mapped[str] = col(String(200))
    notes: Mapped[str] = col(Text, default="")
    emotion: Mapped[str | None] = col(String(40))      # only what the user reports themselves
    planned_stop: Mapped[Decimal | None] = col(Money)
    planned_target: Mapped[Decimal | None] = col(Money)
    trade_id: Mapped[int | None]


class Strategy(Scoped, Base):
    __tablename__ = "strategies"
    name: Mapped[str] = col(String(80))
    template: Mapped[str] = col(String(30))
    params: Mapped[dict] = col(JSON, default=dict)
    universe: Mapped[dict] = col(JSON, default=dict)
    risk: Mapped[dict] = col(JSON, default=dict)


class BacktestRun(Scoped, Base):
    __tablename__ = "backtest_runs"
    name: Mapped[str] = col(String(120))
    config: Mapped[dict] = col(JSON)
    result: Mapped[dict] = col(JSON)


class PaperAccount(Scoped, Base):
    __tablename__ = "paper_accounts"
    name: Mapped[str] = col(String(80))
    capital: Mapped[Decimal] = col(Money)
    cash: Mapped[Decimal] = col(Money)
    strategy: Mapped[dict | None] = col(JSON)          # None = manual only
    controls: Mapped[dict] = col(JSON, default=dict)
    state: Mapped[dict] = col(JSON, default=dict)
    started: Mapped[Date]
    last_date: Mapped[Date | None]
    replay: Mapped[bool] = col(default=False)
    active: Mapped[bool] = col(default=True)


class PaperOrder(Base):
    __tablename__ = "paper_orders"
    id: Mapped[int] = col(primary_key=True)
    account_id: Mapped[int] = col(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = col(String(40))
    side: Mapped[str] = col(String(4))
    kind: Mapped[str] = col(String(8))                 # MARKET|LIMIT|SL
    qty: Mapped[int]
    limit_price: Mapped[Decimal | None] = col(Money)
    stop: Mapped[Decimal | None] = col(Money)          # protective stop for the resulting position
    target: Mapped[Decimal | None] = col(Money)
    trail_pct: Mapped[Decimal | None] = col(Money)
    status: Mapped[str] = col(String(10), default="pending")
    reason: Mapped[str] = col(Text, default="")
    reject: Mapped[str] = col(Text, default="")
    placed: Mapped[Date]                               # last completed session when the order was made
    filled: Mapped[Date | None]
    fill_price: Mapped[Decimal | None] = col(Money)
    charges: Mapped[Decimal | None] = col(Money)
    slippage: Mapped[Decimal | None] = col(Money)
    pnl: Mapped[Decimal | None] = col(Money)
    detail: Mapped[dict] = col(JSON, default=dict)


class PaperPosition(Base):
    __tablename__ = "paper_positions"
    id: Mapped[int] = col(primary_key=True)
    account_id: Mapped[int] = col(ForeignKey("paper_accounts.id", ondelete="CASCADE"), index=True)
    symbol: Mapped[str] = col(String(40))
    qty: Mapped[int]
    avg: Mapped[Decimal] = col(Money)
    cost: Mapped[Decimal] = col(Money)                 # total paid incl. buy charges
    stop: Mapped[Decimal | None] = col(Money)
    target: Mapped[Decimal | None] = col(Money)
    trail_pct: Mapped[Decimal | None] = col(Money)
    opened: Mapped[Date]
    reason: Mapped[str] = col(Text, default="")


class PaperEquity(Base):
    __tablename__ = "paper_equity"
    account_id: Mapped[int] = col(ForeignKey("paper_accounts.id", ondelete="CASCADE"), primary_key=True)
    date: Mapped[Date] = col(primary_key=True)
    equity: Mapped[Decimal] = col(Money)
    cash: Mapped[Decimal] = col(Money)


class Report(Scoped, Base):
    __tablename__ = "reports"
    kind: Mapped[str] = col(String(20))
    date: Mapped[Date]
    data: Mapped[dict] = col(JSON)
    __table_args__ = (UniqueConstraint("user_id", "space", "kind", "date"),)


class BrokerConn(Scoped, Base):
    __tablename__ = "broker_conns"
    broker: Mapped[str] = col(String(20))
    secret: Mapped[str] = col(Text)                    # Fernet-encrypted JSON
    status: Mapped[str] = col(String(20), default="saved")
    last_sync: Mapped[datetime | None]
    message: Mapped[str] = col(String(400), default="")
    __table_args__ = (UniqueConstraint("user_id", "space", "broker"),)


class Setting(Scoped, Base):
    __tablename__ = "settings"
    key: Mapped[str] = col(String(40))
    value: Mapped[dict] = col(JSON)
    __table_args__ = (UniqueConstraint("user_id", "space", "key"),)


SCOPED = [Trade, FoTrade, FundPortfolio, CashFlow, BrokerHolding, MFHolding, FinanceItem, FinanceTxn, NetWorthPoint, Goal, Watch, IpoEntry,
          Alert, Notification, Journal, Strategy, BacktestRun, Report, Setting]
