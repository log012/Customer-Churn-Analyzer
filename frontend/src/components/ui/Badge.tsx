import type { ReactNode } from "react";

type Tone = "low" | "medium" | "high" | "neutral";

const TONE_CLASSES: Record<Tone, string> = {
  low: "bg-risk-low/10 text-risk-low",
  medium: "bg-risk-medium/10 text-risk-medium",
  high: "bg-risk-high/10 text-risk-high",
  neutral: "bg-surface-muted text-text-muted",
};

/** Maps a risk_level string from the API ("Low"/"Medium"/"High") to a tone
 * without the caller needing to know the exact casing/spelling. */
export function riskTone(riskLevel: string): Tone {
  const normalized = riskLevel.toLowerCase();
  if (normalized === "low" || normalized === "medium" || normalized === "high") {
    return normalized;
  }
  return "neutral";
}

interface BadgeProps {
  tone?: Tone;
  children: ReactNode;
}

export function Badge({ tone = "neutral", children }: BadgeProps) {
  return (
    <span
      className={`inline-flex items-center rounded-full px-2.5 py-0.5 text-xs font-medium ${TONE_CLASSES[tone]}`}
    >
      {children}
    </span>
  );
}
