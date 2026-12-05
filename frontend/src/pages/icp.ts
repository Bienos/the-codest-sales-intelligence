import { tr } from "../locale";

/** The ICP map's segments (backend ri/icp.py), in priority order: [key, short chip label, full name, number]. */
export const ICP_SEGMENTS: [string, string, string, string][] = [
  ["fs", "Financial", "Financial Services", "01"],
  ["software", "Software", "Enterprise Software", "03"],
  ["commerce", "Commerce", "Digital Commerce", "02"],
  ["specialist", "Specialist", "Specialist Technology", "04"],
  ["banks", "Banks 5,000+", "Strategic Bank Accounts", "05"],
];

/** How well a sector fits us, in the map's words. */
export const ICP_FIT: Record<string, string> = { high: "High fit", med: "Medium fit", low: "Low fit" };

/** A segment's full name, translated. */
export function icpSegmentName(key: string | null | undefined): string {
  const s = ICP_SEGMENTS.find(([k]) => k === key);
  return s ? tr(s[2]) : "";
}

/** The ICP map's sectors (backend ri/icp.py SECTORS), for labels on rows and pages. */
export const ICP_SECTORS: Record<string, string> = {
  financial_software: "Financial Software", embedded_finance: "Embedded Finance", wealthtech: "WealthTech", merchant_payments: "Merchant & consumer payments",
  payments: "Payments", lending: "Lending & Credit", insurance: "Insurers", asset_management: "Asset management & capital markets",
  banking: "Banking (digital and challenger banks)", fintech: "Fintech", marketplaces: "Marketplaces", retailtech: "RetailTech", ecommerce: "E-commerce",
  insurtech: "InsurTech", regtech: "RegTech", adtech_martech: "AdTech / MarTech", hrtech: "HRTech", healthtech: "HealthTech", iot: "IoT",
  procurementtech: "ProcurementTech", erp_workflow: "ERP / Workflow Platforms", data_analytics: "Data & Analytics", enterprise_saas: "Enterprise SaaS",
  uk_banks: "UK Banks", dach_banks: "DACH Banks", nordic_banks: "Nordic Banks", polish_banks: "Polish Banks", other_banks: "Other large banks",
};

/** The buying committee letters of the ICP map. */
export const ICP_ROLE: Record<string, string> = { C: "Champion", E: "Economic buyer", G: "Gatekeeper", V: "Validator", I: "Influencer" };
