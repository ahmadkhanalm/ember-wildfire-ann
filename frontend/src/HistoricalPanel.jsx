import React, { useState } from "react";
import { Download, History, Info, MapPin } from "lucide-react";
import { line, curveMonotoneX } from "d3-shape";
import { colors, coord, percent, probability, range, short } from "./shared";
import { Score, Weather } from "./Readouts";

function Trend({ data, color }) {
  const [point, focus] = useState(null);
  if (data.length < 2) return <p>One eligible window in the past 30 days.</p>;
  const ps = data.map((d) => d.prob);
  const min = Math.max(0, Math.floor(Math.min(...ps) * 10 - 0.2) / 10),
    max = Math.min(1, Math.ceil(Math.max(...ps) * 10 + 0.2) / 10);
  const x = (i) => (i * 300) / (ps.length - 1),
    y = (p) => (80 * (max - p)) / (max - min);
  const path = line()
    .x((p, i) => x(i))
    .y(y)
    .curve(curveMonotoneX)(ps);
  const i = point ?? ps.length - 1;
  return (
    <div className="trend" onPointerLeave={() => focus(null)}>
      <div className="yaxis">
        {[max, (max + min) / 2, min].map((n) => (
          <span key={n}>{percent(n, 0)}</span>
        ))}
      </div>
      <div className="chart">
        <svg
          viewBox="0 0 300 80"
          preserveAspectRatio="none"
          onPointerMove={(e) => {
            const r = e.currentTarget.getBoundingClientRect();
            focus(
              Math.max(
                0,
                Math.min(
                  ps.length - 1,
                  Math.round(
                    ((e.clientX - r.left) / r.width) * (ps.length - 1),
                  ),
                ),
              ),
            );
          }}
        >
          <defs>
            <linearGradient id="shade" x1="0" y1="0" x2="0" y2="1">
              <stop stopColor={color} stopOpacity=".23" />
              <stop offset="1" stopColor={color} stopOpacity=".01" />
            </linearGradient>
          </defs>
          {[0, 40, 80].map((v) => (
            <path
              key={v}
              d={"M0 " + v + "H300"}
              stroke="#d9dedc"
              strokeDasharray="4 4"
            />
          ))}
          <path d={path + "L300,80L0,80Z"} fill="url(#shade)" />
          <path
            d={path}
            fill="none"
            stroke={color}
            strokeWidth="2.3"
            vectorEffect="non-scaling-stroke"
          />
          {point !== null && (
            <path
              d={"M" + x(i) + " 0V80"}
              stroke={color}
              strokeDasharray="2 3"
            />
          )}
          <circle
            cx={x(i)}
            cy={y(ps[i])}
            r="4"
            fill={color}
            stroke="white"
            strokeWidth="1.5"
          />
        </svg>
        {point !== null && (
          <output style={{ left: Math.max(14, Math.min(86, x(i) / 3)) + "%" }}>
            {short(data[i].date)} · {probability(ps[i])}
          </output>
        )}
        <div className="xaxis">
          {Array.from(
            new Set([
              0,
              Math.floor(ps.length / 3),
              Math.floor((ps.length * 2) / 3),
              ps.length - 1,
            ]),
          ).map((n) => (
            <span key={n}>{short(data[n].date)}</span>
          ))}
        </div>
      </div>
    </div>
  );
}

function download(data, date) {
  const keys = [
    "date",
    "window_end",
    "input_end",
    "id",
    "state",
    "lat",
    "lon",
    "prob",
    "tier",
    "actual",
  ];
  const csv = [
    keys.join(","),
    ...data.cells.map((c) => keys.map((k) => c[k] ?? data[k]).join(",")),
  ].join("\r\n");
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv" }));
  a.download = "Ember-" + date + ".csv";
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

export default function Panel({ c, detail, data, name, guide, model }) {
  const p = c.prob,
    tier = c.tier,
    color = colors[tier],
    weather = detail?.weather;

  return (
    <aside>
      <section>
        <div className="row">
          <div className="eyebrow">
            <MapPin size={15} /> Selected area
          </div>
          <button
            className="icon"
            aria-label="Download all cells as CSV"
            title="Download all cells as CSV"
            onClick={() => download(data, data.date)}
          >
            <Download size={17} />
          </button>
        </div>
        <h1>{name}</h1>
        <div className="meta">
          {coord(c)} <span>·</span> {c.id}
        </div>
      </section>
      <section>
        <div className="row">
          <h3>
            Wildfire probability{" "}
            <button
              className="inline"
              aria-label="How risk is calculated"
              onClick={guide}
            >
              <Info size={15} />
            </button>
          </h3>
          <span className="muted">7-day window</span>
        </div>
        <Score score={p} tier={tier} band={model.watch_band} />
      </section>
      <section>
        <div className="row">
          <h3>Risk trend</h3>
          <span className="muted">Past 30 days</span>
        </div>
        {detail ? (
          <Trend key={c.id + data.date} data={detail.history} color={color} />
        ) : (
          <div className="skeleton" />
        )}
      </section>
      <section>
        <div className="row">
          <h3>Weather inputs</h3>
          <span className="muted">{short(data.input_end, true)}</span>
        </div>
        <Weather weather={weather} />
      </section>
      <section className="observed">
        <History size={19} />
        <div>
          <h3>{c.actual ? "Wildfire reported" : "No wildfire reported"}</h3>
          <small>Observed · {range(data.date)}</small>
        </div>
      </section>
    </aside>
  );
}
