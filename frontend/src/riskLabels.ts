import type { RiskLabel } from "./types";

export const DEFAULT_RISK_LABELS: RiskLabel[] = [
  "夸大宣传",
  "资质缺失",
  "特殊行业前置审查缺失",
  "禁投行业",
  "绝对化用语",
  "功效收益承诺",
  "价格优惠误导",
  "广告可识别性不足",
  "落地页不一致",
  "违背社会良好风尚",
  "无科学事实依据",
  "性感低俗",
  "暴恐",
  "正常",
];

export const RISK_LABEL_OPTIONS: RiskLabel[] = DEFAULT_RISK_LABELS.filter((label) => label !== "正常");
