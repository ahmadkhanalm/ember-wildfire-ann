import React from "react";
import { CloudRain, Droplets, Thermometer, Wind } from "lucide-react";
import Risk from "./Risk";
import { percent, probability } from "./shared";

// Both modes draw the same calibrated probability and use the saved tier cutoffs.
export function Score({ score: p, tier, band: [lo, hi] }) {
  return (
    <>
      <div className="prob">
        <strong>
          {probability(p).slice(0, -1)}
          <span>%</span>
        </strong>
        <Risk tier={tier} />
      </div>
      <div
        className="scale"
        style={{
          gridTemplateColumns: lo + "fr " + (hi - lo) + "fr " + (1 - hi) + "fr",
        }}
      >
        <div />
        <div />
        <div />
        <b style={{ left: percent(p) }} />
      </div>
      <div className="row ticks">
        <span>0%</span>
        <span>100%</span>
      </div>
    </>
  );
}

export function Weather({ weather }) {
  return (
    <div className="weather">
      {[
        [Thermometer, "Max temp", weather?.temp_c, "°C"],
        [Wind, "Wind speed", weather?.wind_ms, " m/s"],
        [Droplets, "Humidity", weather?.humidity_pct, "%"],
        [CloudRain, "Precipitation", weather?.precip_mm, " mm"],
      ].map(([Icon, label, n, u]) => (
        <div key={label}>
          <Icon />
          <div>
            <small>{label}</small>
            <b>{n == null ? "—" : n.toFixed(1) + u}</b>
          </div>
        </div>
      ))}
    </div>
  );
}
