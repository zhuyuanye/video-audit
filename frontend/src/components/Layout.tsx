import { Database, MessageSquareText, Settings, Video } from "lucide-react";
import type { ViewKey } from "../types";

interface LayoutProps {
  activeView: ViewKey;
  title: string;
  onNavigate: (view: ViewKey) => void;
  children: React.ReactNode;
}

const navItems: Array<{
  view: ViewKey;
  label: string;
  icon: React.ComponentType<{ size?: number }>;
}> = [
  { view: "audit-list", label: "视频审核", icon: Video },
  { view: "knowledge", label: "知识库管理", icon: Database },
  { view: "config", label: "系统配置", icon: Settings },
  { view: "manual-review", label: "人工复核", icon: MessageSquareText },
];

export function Layout({ activeView, title, onNavigate, children }: LayoutProps) {
  const today = new Intl.DateTimeFormat("zh-CN", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  })
    .format(new Date())
    .replace(/\//g, "-");

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <strong>智能视频审核</strong>
          <span>MVP 管理后台</span>
        </div>
        <nav className="main-nav" aria-label="主导航">
          {navItems.map(({ view, label, icon: Icon }) => {
            const active = activeView === view || (activeView === "audit-detail" && view === "audit-list");
            return (
              <button
                type="button"
                key={view}
                aria-label={label}
                className={active ? "active" : ""}
                onClick={() => onNavigate(view)}
                title={label}
              >
                <Icon size={20} />
                <span>{label}</span>
              </button>
            );
          })}
        </nav>
      </aside>

      <main className="workspace">
        <header className="topbar">
          <h1>{title}</h1>
          <div className="operator">审核运营 · 今天 {today}</div>
        </header>
        <div className="page-frame">{children}</div>
      </main>
    </div>
  );
}
