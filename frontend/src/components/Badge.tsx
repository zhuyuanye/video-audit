import type { KnowledgeStatus, TaskStatus } from "../types";

type BadgeTone = "neutral" | "processing" | "risk" | "pass" | "manual" | "failed" | "qwen";

interface BadgeProps {
  children: React.ReactNode;
  tone?: BadgeTone;
}

export function Badge({ children, tone = "neutral" }: BadgeProps) {
  return <span className={`badge badge-${tone}`}>{children}</span>;
}

export function taskStatusTone(status: TaskStatus): BadgeTone {
  if (status === "completed") return "pass";
  if (status === "failed") return "failed";
  if (status === "manual_review") return "manual";
  if (status === "reviewing") return "qwen";
  if (status === "audio_reviewing") return "processing";
  if (status === "pending") return "neutral";
  return "processing";
}

export function knowledgeStatusTone(status: KnowledgeStatus): BadgeTone {
  if (status === "enabled") return "pass";
  if (status === "failed") return "failed";
  if (status === "processing") return "processing";
  return "neutral";
}

export function riskTone(risk: boolean | null): BadgeTone {
  if (risk === true) return "risk";
  if (risk === false) return "pass";
  return "manual";
}
