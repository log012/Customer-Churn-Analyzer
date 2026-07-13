import { riskTone } from "./Badge";

interface GaugeProps {
  value: number; // 0-10
  riskLevel: string;
  size?: number;
}

// A circular progress ring rather than a semicircular speedometer - a more
// standard, more robust-to-implement-correctly gauge pattern (no SVG arc-
// path trigonometry to get wrong), same purpose: "how risky, at a glance."
const RING_COLOR_VARS: Record<string, string> = {
  low: "var(--color-risk-low)",
  medium: "var(--color-risk-medium)",
  high: "var(--color-risk-high)",
  neutral: "var(--color-text-muted)",
};

export function Gauge({ value, riskLevel, size = 120 }: GaugeProps) {
  const strokeWidth = 10;
  const radius = size / 2 - strokeWidth;
  const circumference = 2 * Math.PI * radius;
  const fraction = Math.max(0, Math.min(1, value / 10));
  const offset = circumference * (1 - fraction);
  const color = RING_COLOR_VARS[riskTone(riskLevel)];

  return (
    <div style={{ width: size, height: size }} className="relative">
      <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke="var(--color-border)"
          strokeWidth={strokeWidth}
        />
        <circle
          cx={size / 2}
          cy={size / 2}
          r={radius}
          fill="none"
          stroke={color}
          strokeWidth={strokeWidth}
          strokeLinecap="round"
          strokeDasharray={circumference}
          strokeDashoffset={offset}
          transform={`rotate(-90 ${size / 2} ${size / 2})`}
        />
      </svg>
      <div className="absolute inset-0 flex flex-col items-center justify-center">
        <span className="text-2xl font-semibold text-text">{value}/10</span>
        <span className="text-xs text-text-muted">{riskLevel}</span>
      </div>
    </div>
  );
}
