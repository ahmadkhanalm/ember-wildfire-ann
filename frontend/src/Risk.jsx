import React from "react";
import { colors } from "./shared";

const tiers = {
  LOW: { label: "Low risk", level: 1 },
  WATCH: { label: "Watch", level: 2 },
  HIGH: { label: "High risk", level: 3 },
};

export function RiskIcon({ tier, size = 18 }) {
  return (
    <svg
      className="riskIcon"
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 18 18"
    >
      {[6, 10, 14].map((height, index) => (
        <rect
          key={height}
          x={1 + index * 6}
          y={16 - height}
          width="4"
          height={height}
          rx="1"
          fill={index < tiers[tier].level ? colors[tier] : "#DCE3E2"}
        />
      ))}
    </svg>
  );
}

export default function Risk({ tier }) {
  return (
    <span className={"tag " + tier}>
      <RiskIcon tier={tier} />
      {tiers[tier].label}
    </span>
  );
}
