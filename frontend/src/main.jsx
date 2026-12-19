import React, { useState, useEffect, useRef } from "react";
import { createRoot } from "react-dom/client";
import {
  Map as MapIcon,
  ChartNoAxesCombined,
  BookOpen,
  CalendarDays,
  ChevronLeft,
  ChevronRight,
  Play,
  Pause,
  MapPin,
  Info,
  Wind,
  Droplets,
  CloudRain,
  Thermometer,
  Download,
  X,
  Radio,
  SlidersHorizontal,
  Cpu,
  Unplug,
  LoaderCircle,
  History,
  ChevronDown,
} from "lucide-react";
import { line, curveMonotoneX } from "d3-shape";
import "@fontsource-variable/manrope";
import "./style.css";
import Live from "./Live";
import MapView from "./MapView";
import Risk from "./Risk";
import {
  percent,
  probability,
  range,
  short,
  coord,
  read,
  colors,
  fmt,
  add,
} from "./shared";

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

function Panel({ c, detail, data, name, guide, model }) {
  const p = c.prob,
    tier = c.tier,
    color = colors[tier],
    weather = detail?.weather;
  const [lo, hi] = model.watch_band;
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
            gridTemplateColumns:
              lo + "fr " + (hi - lo) + "fr " + (1 - hi) + "fr",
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

function Timeline({ model, date, setDate, playing, setPlaying }) {
  const { start, end } = model;
  const days = (Date.parse(end) - Date.parse(start)) / 86400000;
  const day = (Date.parse(date) - Date.parse(start)) / 86400000;
  const input = useRef();
  function change(d) {
    setPlaying(false);
    if (d >= start && d <= end) setDate(d);
  }
  return (
    <div className="timeline">
      <div className="datePicker">
        <button onClick={() => input.current.showPicker?.()}>
          <CalendarDays size={19} />
          <span>
            <small>Historical window</small>
            <b>{range(date)}</b>
          </span>
          <ChevronDown size={15} />
        </button>
        <input
          aria-label="Window start date"
          ref={input}
          type="date"
          min={start}
          max={end}
          value={date}
          onChange={(e) => change(e.target.value)}
        />
      </div>
      <div className="transport">
        <button
          aria-label="Previous day"
          disabled={day === 0}
          onClick={() => change(add(date, -1))}
        >
          <ChevronLeft />
        </button>
        <button
          className="play"
          aria-label={playing ? "Pause playback" : "Play daily windows"}
          onClick={() => {
            if (day === days) setDate(start);
            setPlaying(!playing);
          }}
        >
          {playing ? (
            <Pause size={16} fill="currentColor" />
          ) : (
            <Play size={15} fill="currentColor" />
          )}
        </button>
        <button
          aria-label="Next day"
          disabled={day === days}
          onClick={() => change(add(date, 1))}
        >
          <ChevronRight />
        </button>
      </div>
      <div className="slider">
        <input
          type="range"
          aria-label="Historical window start"
          min="0"
          max={days}
          value={day}
          style={{ "--fill": percent(day / days, 4) }}
          onChange={(e) => change(add(start, +e.target.value))}
        />
        <div className="row">
          <small>{short(start, true)}</small>
          <small>{short(end, true)}</small>
        </div>
      </div>
    </div>
  );
}

function Performance({ model }) {
  const m = model.metrics;
  return (
    <main className="performance">
      <div>
        <div className="eyebrow">
          <Cpu size={16} /> Weekly ANN v3
        </div>
        <h1>Model performance</h1>
        <p>
          2022–2024 test set · {fmt(m.rows)} overlapping seven-day windows · 50
          states combined
        </p>
        <div className="scores">
          {[
            ["Accuracy", m.accuracy],
            ["Precision", m.precision],
            ["Recall", m.recall],
            ["F1 score", m.f1],
            ["ROC AUC", m.auc],
            ["Average precision", m.ap],
          ].map(([name, n]) => (
            <div key={name}>
              <small>{name}</small>
              <b>{percent(n, 2)}</b>
            </div>
          ))}
        </div>
        <div className="halves">
          <section>
            <h2>Decisions by outcome</h2>
            <p>Binary threshold of {percent(model.threshold, 2)}.</p>
            <table>
              <thead>
                <tr>
                  <th>Predicted</th>
                  <th>Reported</th>
                  <th>No report</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th>Fire</th>
                  <td className="correct">{fmt(m.tp)}</td>
                  <td>{fmt(m.fp)}</td>
                </tr>
                <tr>
                  <th>No fire</th>
                  <td>{fmt(m.fn)}</td>
                  <td className="correct">{fmt(m.tn)}</td>
                </tr>
              </tbody>
            </table>
          </section>
          <section>
            <h2>Performance by year</h2>
            <table>
              <thead>
                <tr>
                  <th>Year</th>
                  <th>Windows</th>
                  <th>Accuracy</th>
                  <th>Avg. precision</th>
                </tr>
              </thead>
              <tbody>
                {model.years.map((y) => (
                  <tr key={y.year}>
                    <th>{y.year}</th>
                    <td>{fmt(y.rows)}</td>
                    <td>{percent(y.accuracy, 2)}</td>
                    <td>{percent(y.ap, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>
        </div>
        <h2>Reading the results</h2>
        <p>
          Predicting no fire for every window scores {percent(m.baseline, 2)}.
          The ANN scores {percent(m.accuracy, 2)} across the full test set. On
          the {percent(m.coverage)} of windows classified as High or Low,
          accuracy reaches {percent(m.firm_accuracy, 2)}. That figure excludes
          Watch.
        </p>
        <p>
          The five networks trained on 2016–2019, tuned on 2020 and used 2021
          for calibration. Results reflect archived data. Coverage varies by
          state and year, and overlapping windows can include the same
          discovery.
        </p>
      </div>
    </main>
  );
}
function Guide({ model, close }) {
  const ref = useRef();
  useEffect(() => {
    ref.current.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label="Explorer guide"
      onClose={close}
      onClick={(e) => {
        if (e.target === ref.current) close();
      }}
    >
      <article>
        <div className="row">
          <h2>Explorer guide</h2>
          <button className="icon" onClick={close} aria-label="Close guide">
            <X size={19} />
          </button>
        </div>
        <h3>What does a point represent?</h3>
        <p>
          Each marker represents a nominal 160 km grid cell. Select one to see
          the estimated chance of at least one wildfire discovery in the
          selected week. Larger markers indicate higher probabilities. Switch to
          Observed to see recorded outcomes.
        </p>
        <h3>How does inference work?</h3>
        <p>
          Five frozen neural networks process 159 features locally. Inputs end
          seven days before the window starts. The app averages and calibrates
          the predictions. The chart tracks successive window starts, not daily
          fire counts.
        </p>
        <h3>Risk levels</h3>
        <dl className="riskKey">
          <dt>
            <Risk tier="LOW" />
          </dt>
          <dd>Below {percent(model.watch_band[0], 2)}</dd>
          <dt>
            <Risk tier="WATCH" />
          </dt>
          <dd>
            {percent(model.watch_band[0], 2)} to below{" "}
            {percent(model.watch_band[1], 2)}
          </dd>
          <dt>
            <Risk tier="HIGH" />
          </dt>
          <dd>{percent(model.watch_band[1], 2)} and above</dd>
        </dl>
        <small>Low still carries risk.</small>
        <h3>Live forecast</h3>
        <p>
          Choose a grid cell and run the model. The server requests recent
          conditions for the selected area. The window starts seven days after
          the latest complete weather day. Gray markers have no current score.
          Daymet values are estimated and the incident source differs from
          training. The historical accuracy does not apply.
        </p>
        <h3>Manual scenarios</h3>
        <p>
          Choose a grid cell and an archived window, or use a recent live run
          for that cell. Edit the weather seven days before the window. The
          difference is shown in percentage points (pp). The scenario does not
          change saved data.
        </p>
        <h3>Historical explorer</h3>
        <p>
          The available window starts run from {short(model.start, true)} to{" "}
          {short(model.end, true)}. Missing cells lack eligible data. A missing
          report does not establish that an area was fire-free. This tool does
          not issue live warnings.
        </p>
        <small>
          Terrain by Natural Earth ·{" "}
          <a href="/docs" target="_blank" rel="noreferrer">
            Local API documentation
          </a>
        </small>
      </article>
    </dialog>
  );
}

function App() {
  const [model, setModel] = useState(),
    [geo, setGeo] = useState(),
    [names, setNames] = useState({});
  const [date, setDate] = useState("2024-07-15"),
    [id, setId] = useState("CA_-14_9"),
    [data, setData] = useState(),
    [detail, setDetail] = useState();
  const [error, setError] = useState(""),
    [guide, setGuide] = useState(false),
    [playing, setPlaying] = useState(false),
    [page, setPage] = useState(
      location.hash === "#manual"
        ? "manual"
        : location.hash === "#live"
          ? "live"
          : "map",
    );
  useEffect(() => {
    function navigate() {
      setPage(
        location.hash === "#manual"
          ? "manual"
          : location.hash === "#live"
            ? "live"
            : location.hash === "#model"
              ? "model"
              : "map",
      );
      setPlaying(false);
    }
    navigate();
    window.addEventListener("hashchange", navigate);
    return () => window.removeEventListener("hashchange", navigate);
  }, []);
  const fail = (e) => {
    if (e.name !== "AbortError") {
      setError(e.message);
      setPlaying(false);
    }
  };
  useEffect(() => {
    const timeout = AbortSignal.timeout(15000);
    Promise.all([read("/api/model", timeout), read("/states.json", timeout)])
      .then(([m, g]) => {
        setNames(
          Object.fromEntries(
            g.features.map((f) => [f.properties.state, f.properties.name]),
          ),
        );
        setGeo(g);
        setModel(m);
      })
      .catch(() => fail(Error("Cannot load Ember. Check the local server.")));
  }, []);
  useEffect(() => {
    if (page !== "map" || data?.date === date) return;
    const ac = new AbortController();
    const timer = setTimeout(
      () =>
        read("/api/map?date=" + date, ac.signal)
          .then((d) => {
            setData(d);
            setError("");
          })
          .catch(fail),
      70,
    );
    return () => {
      clearTimeout(timer);
      ac.abort();
    };
  }, [date, page, data?.date]);
  const current = data?.cells.find((c) => c.id === id);
  const missing = !current && data;
  const fallback = missing ? { id, state: id.split("_")[0] } : current;
  const busy = page === "map" && data?.date !== date;
  const visibleError = !model || page === "map" ? error : "";
  useEffect(() => {
    if (page !== "map" || !current || busy) return;
    const ac = new AbortController();
    read("/api/cell/" + current.id + "?date=" + date, ac.signal)
      .then(setDetail)
      .catch(fail);
    return () => ac.abort();
  }, [current, date, busy, page]);
  useEffect(() => {
    if (playing && !busy) {
      if (date === model.end) {
        setPlaying(false);
        return;
      }
      const timer = setTimeout(() => setDate(add(date, 1)), 1100);
      return () => clearTimeout(timer);
    }
  }, [playing, busy, date]);
  return (
    <>
      <header>
        <div className="brand">
          <img src="/ember-logo.svg" alt="Ember" width="110" height="32" />
        </div>
        <nav>
          {[
            ["map", MapIcon, "Risk explorer"],
            ["live", Radio, "Live forecast"],
            ["manual", SlidersHorizontal, "Manual"],
            ["model", ChartNoAxesCombined, "Performance"],
          ].map(([key, Icon, label]) => (
            <button
              key={key}
              onClick={() => {
                setPage(key);
                location.hash = key;
                setPlaying(false);
              }}
              aria-current={page === key ? "page" : undefined}
            >
              <Icon size={18} />
              {label}
            </button>
          ))}
        </nav>
        <span className="version">Weekly ANN v3</span>
        <div className="status">
          {visibleError ? (
            <Unplug size={16} color="#b93d17" aria-hidden="true" />
          ) : busy ? (
            <LoaderCircle size={16} className="spinning" aria-hidden="true" />
          ) : (
            <Cpu size={16} color="#167960" aria-hidden="true" />
          )}
          {visibleError
            ? "Disconnected"
            : busy
              ? "Computing…"
              : "Local inference"}
        </div>
        <button
          className="guide"
          aria-label="Explorer guide"
          onClick={() => {
            setPlaying(false);
            setGuide(true);
          }}
          disabled={!model}
        >
          <BookOpen size={17} />
          <span>Guide</span>
        </button>
      </header>
      {visibleError ? (
        <div className="notice">
          {error}
          <button onClick={() => location.reload()}>Retry</button>
        </div>
      ) : !model || (!data && page === "map") ? (
        <div className="notice">Loading local model…</div>
      ) : (
        <>
          {data && (
            <main className="workspace" hidden={page !== "map"}>
              <div className="left" aria-busy={busy}>
                <MapView
                  geo={geo}
                  names={names}
                  cells={data.cells}
                  current={fallback}
                  onPick={(c) => setId(c.id)}
                />
                <Timeline {...{ model, date, setDate, playing, setPlaying }} />
              </div>
              {missing ? (
                <aside>
                  <section>
                    <h3>
                      {names[fallback.state]} · {id}
                    </h3>
                    <p>
                      No eligible record for this window. Select a different
                      marker or start date.
                    </p>
                  </section>
                </aside>
              ) : (
                <Panel
                  c={current}
                  name={names[current.state]}
                  detail={
                    detail?.date === data.date && detail?.id === current.id
                      ? detail
                      : null
                  }
                  data={data}
                  model={model}
                  guide={() => {
                    setPlaying(false);
                    setGuide(true);
                  }}
                />
              )}
            </main>
          )}
          {(page === "live" || page === "manual") && (
            <Live
              manual={page === "manual"}
              referenceDate={date}
              geo={geo}
              names={names}
              initialId={id}
              model={model}
            />
          )}
          {page === "model" && <Performance model={model} />}
        </>
      )}
      {guide && <Guide model={model} close={() => setGuide(false)} />}
    </>
  );
}
createRoot(document.getElementById("root")).render(<App />);
