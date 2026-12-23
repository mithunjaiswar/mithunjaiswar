import { Activity, Banknote, Bell, BookOpen, Bot, Briefcase, CalendarDays, CandlestickChart, ClipboardList, Coins, FileText, FlaskConical, Gauge, Grid3x3, Landmark, LayoutDashboard, LineChart, Newspaper, NotebookPen, PieChart, PiggyBank, Radar, Rocket, ScanSearch, Search, Settings, ShieldAlert, Sigma, TrendingUp, Workflow } from "lucide-react";
type Item = [path: string, label: string, icon: typeof Bell, key?: string];
export const NAV: [string, Item[]][] = [
  ["", [["/", "Overview", LayoutDashboard, "o"], ["/market", "Live Market", Activity, "m"]]],
  ["Portfolio", [["/portfolio", "My Portfolio", Briefcase, "p"], ["/holdings", "Holdings", PieChart, "h"], ["/positions", "Open Positions", ClipboardList], ["/pnl", "Profit and Loss", TrendingUp, "l"]]],
  ["Research", [["/stock", "Stock Research", Search, "s"], ["/analyst", "AI Market Analyst", Bot, "a"], ["/charts", "Advanced Charts", CandlestickChart, "c"], ["/academy", "Candlestick Academy", BookOpen], ["/technical", "Technical Analysis", Sigma], ["/fundamental", "Fundamental Analysis", Landmark], ["/screener", "Stock Screener", ScanSearch], ["/heatmap", "Market Heatmap", Grid3x3], ["/news", "News Intelligence", Newspaper, "n"], ["/opportunities", "Opportunities", Radar]]],
  ["Trading", [["/risk", "Risk Management", ShieldAlert, "r"], ["/paper", "Paper Trading", Gauge], ["/strategy", "Strategy Builder", Workflow], ["/backtest", "Backtesting", FlaskConical, "b"], ["/journal", "Trading Journal", NotebookPen, "j"]]],
  ["Money", [["/finance", "Personal Finance", PiggyBank, "f"], ["/wealth", "Wealth Tracker", Banknote, "w"], ["/dividends", "Dividend Tracker", Coins], ["/ipo", "IPO Tracker", Rocket], ["/funds", "Mutual Funds", LineChart]]],
  ["More", [["/calendar", "Economic Calendar", CalendarDays], ["/alerts", "Alerts", Bell], ["/reports", "Reports", FileText], ["/settings", "Settings", Settings]]],
];
export const ALL = NAV.flatMap((g) => g[1]);
