import type { RiskLabel } from "./types";

export const DEFAULT_RISK_LABELS: RiskLabel[] = ["夸大宣传", "违背社会良好风尚", "无科学事实依据", "性感低俗", "暴恐", "正常"];

export const RISK_LABEL_OPTIONS: RiskLabel[] = DEFAULT_RISK_LABELS.filter((label) => label !== "正常");
