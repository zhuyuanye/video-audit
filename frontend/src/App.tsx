import { useMemo, useState } from "react";
import { Layout } from "./components/Layout";
import { AuditDetailPage } from "./pages/AuditDetailPage";
import { AuditListPage } from "./pages/AuditListPage";
import { ConfigPage } from "./pages/ConfigPage";
import { KnowledgePage } from "./pages/KnowledgePage";
import { ManualReviewPage } from "./pages/ManualReviewPage";
import type { ViewKey } from "./types";

const viewTitles: Record<ViewKey, string> = {
  "audit-list": "视频审核列表",
  "audit-detail": "视频审核详情",
  knowledge: "知识库管理",
  config: "系统配置",
  "manual-review": "人工复核面板",
};

export default function App() {
  const [activeView, setActiveView] = useState<ViewKey>("audit-list");
  const [selectedTaskId, setSelectedTaskId] = useState("audit_task_001");

  const page = useMemo(() => {
    if (activeView === "audit-list") {
      return (
        <AuditListPage
          onNavigate={setActiveView}
          onSelectTask={(taskId) => {
            setSelectedTaskId(taskId);
          }}
        />
      );
    }
    if (activeView === "audit-detail") {
      return <AuditDetailPage onNavigate={setActiveView} taskId={selectedTaskId} />;
    }
    if (activeView === "knowledge") return <KnowledgePage />;
    if (activeView === "config") return <ConfigPage />;
    return <ManualReviewPage />;
  }, [activeView, selectedTaskId]);

  return (
    <Layout activeView={activeView} onNavigate={setActiveView} title={viewTitles[activeView]}>
      {page}
    </Layout>
  );
}
