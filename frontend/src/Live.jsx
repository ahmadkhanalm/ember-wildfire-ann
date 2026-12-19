import React, { useEffect, useRef, useState } from "react";
import {
  Radio,
  MapPin,
  Thermometer,
  Droplets,
  CloudRain,
  Wind,
  ArrowRight,
  LoaderCircle,
  Info,
  CalendarDays,
  Check,
  X,
  RotateCw,
} from "lucide-react";
import Manual from "./Manual";
import MapView from "./MapView";
import { read, coord, range, short, probability, percent } from "./shared";

const checks = [
  ["weather", "Weather & solar", "30 days"],
  ["drought", "US Drought Monitor", "Weekly"],
  ["fires", "NIFC wildfire reports", "Up to 730 days"],
  ["snow", "ECMWF snow water", "Hourly"],
  ["model", "Five neural networks", "Local CPU"],
];

export default function Live({
  geo,
  names,
  initialId,
  model,
  manual,
  referenceDate,
}) {
  const [simulation, setSimulation] = useState(null);
  const [grid, setGrid] = useState([]),
    [id, select] = useState(initialId);
  const [result, setResult] = useState(null),
    [pending, setPending] = useState(null);
  const [error, setError] = useState(""),
    [clock, setClock] = useState(Date.now());
  const request = useRef(null),
    panel = useRef(null);
  const [stages, setStages] = useState({});
  const [gridAttempt, retryGrid] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 10000);
    setError("");
    read("/api/live/grid", controller.signal)
      .then(setGrid)
      .catch(() =>
        setError("Cannot load the grid. Check the local Ember server."),
      )
      .finally(() => clearTimeout(timeout));
    return () => {
      clearTimeout(timeout);
      controller.abort();
    };
  }, [gridAttempt]);
  useEffect(
    () => () => {
      request.current?.abort();
      request.current = null;
    },
    [],
  );
  function cancel() {
    request.current?.abort();
    request.current = null;
    setPending(null);
  }
  useEffect(() => {
    if (manual) cancel();
    panel.current?.scrollTo(0, 0);
  }, [manual, id]);
  useEffect(() => {
    const timer = setInterval(
      () => setClock(Date.now()),
      pending ? 1000 : 30000,
    );
    return () => clearInterval(timer);
  }, [pending]);
  useEffect(() => {
    if (!pending) return;
    const controller = new AbortController();
    let timer;
    async function poll() {
      try {
        const body = await read(
          "/api/live/status/" + encodeURIComponent(pending.id),
          controller.signal,
        );
        if (!controller.signal.aborted && body.running) setStages(body.stages);
      } catch {
        // The forecast request handles connection errors and the overall deadline.
      }
      if (!controller.signal.aborted) timer = setTimeout(poll, 900);
    }
    timer = setTimeout(poll, 400);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [pending]);
  async function forecast(refresh = false) {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    const timeout = setTimeout(() => controller.abort(), 65000);
    const now = Date.now();
    panel.current?.scrollTo(0, 0);
    setStages({ weather: "Connecting" });
    setClock(now);
    setPending({ id, time: now });
    setError("");
    try {
      const response = await fetch(
        "/api/live/cell/" +
          encodeURIComponent(id) +
          (refresh ? "?refresh=true" : ""),
        {
          cache: "no-store",
          signal: controller.signal,
        },
      );
      const body = await response.json().catch(() => null);
      if (request.current !== controller) return;
      if (!body)
        throw Error("The server sent an incomplete response. Please retry.");
      if (!response.ok) throw Error(body.detail || "No forecast available.");
      if (
        body.id !== id ||
        !Number.isFinite(body.prob) ||
        body.prob < 0 ||
        body.prob > 1 ||
        body.features !== model.features ||
        Object.keys(body.inputs || {}).length !== model.features ||
        !(Date.parse(body.expires_utc) > Date.now())
      )
        throw Error("The forecast is incomplete or expired. Please retry.");
      setClock(Date.now());
      setResult(body);
      setSimulation(null);
    } catch (e) {
      if (request.current === controller)
        setError(
          controller.signal.aborted
            ? "No response within 65 seconds. Check the local server and retry."
            : e instanceof TypeError
              ? "Connection lost. Check that Ember is running and try again."
              : e.message,
        );
    } finally {
      clearTimeout(timeout);
      if (request.current === controller) {
        request.current = null;
        setPending(null);
      }
    }
  }
  if (!grid.length)
    return (
      <div className="notice">
        {error || "Loading model grid…"}
        {error && (
          <button onClick={() => retryGrid(gridAttempt + 1)}>Retry</button>
        )}
      </div>
    );
  const expired = result && clock >= Date.parse(result.expires_utc);
  const currentScore =
    result?.id === id && !expired && !pending ? result : null;
  const current = grid.find((c) => c.id === id);
  const displayed = manual
    ? simulation?.id === id
      ? simulation
      : null
    : currentScore;
  const points = grid.map((c) =>
    c.id === displayed?.id ? { ...c, ...displayed } : c,
  );
  const s = currentScore,
    weather = s?.weather;
  const running = pending?.id === id;
  return (
    <main className="workspace live">
      <div className="left">
        <MapView
          geo={geo}
          names={names}
          cells={points}
          current={current}
          live
          manual={manual}
          onPick={(c) => {
            if (c.id !== id) cancel();
            select(c.id);
            setSimulation(null);
            setError("");
          }}
        />
        <div className="timeline liveTimeline">
          <CalendarDays size={21} />
          <div>
            <small>
              {manual
                ? "Manual scenario"
                : s
                  ? "Forecast window"
                  : "Seven-day outlook"}
            </small>
            <strong>
              {displayed
                ? range(displayed.date)
                : manual
                  ? "Edit weather to compare"
                  : running
                    ? "Checking live inputs"
                    : "Ready to forecast"}
            </strong>
          </div>
          <div className="liveExplanation">
            {manual
              ? "Changes stay in this scenario only."
              : s
                ? "Inputs through " + short(s.input_end, true) + " UTC"
                : "The forecast starts seven days after the last complete weather day."}
          </div>
        </div>
      </div>
      <aside ref={panel} aria-live="polite">
        <section>
          <div className="row">
            <div className="eyebrow">
              <MapPin size={15} /> Selected area
            </div>
            <span className="experiment">Experimental</span>
          </div>
          <h1>{names[current.state]}</h1>
          <div className="meta">
            {coord(current)} · {id}
          </div>
          {!manual && !s && !running && (
            <button className="runForecast" onClick={() => forecast(!!error)}>
              {error ? <RotateCw size={17} /> : <Radio size={18} />}
              {error ? "Retry live forecast" : "Run live forecast"}
              <ArrowRight size={17} />
            </button>
          )}
          {!manual && running && (
            <div className="runStatus row">
              <span>
                <LoaderCircle className="spinning" size={17} /> Fetching inputs
                · {Math.max(0, Math.floor((clock - pending.time) / 1000))}s
              </span>
              <button onClick={cancel}>
                <X size={16} /> Cancel
              </button>
            </div>
          )}
          {!manual && error && (
            <p className="liveError" role="alert">
              {error}
              {s && (
                <>
                  {" "}
                  Showing the previous result.{" "}
                  <button onClick={() => forecast(true)}>Retry refresh</button>
                </>
              )}
            </p>
          )}
          {!manual && !running && expired && result?.id === id && (
            <p>Inputs expired. Run again for a fresh forecast.</p>
          )}
        </section>
        {manual ? (
          <Manual
            key={id + (s?.requested_utc || "")}
            cell={current}
            live={s}
            model={model}
            referenceDate={referenceDate}
            onScore={setSimulation}
          />
        ) : s ? (
          <>
            <section>
              <div className="row">
                <h3>Weekly model score</h3>
                <small>
                  {s.cached ? "Cached" : "Computed"} ·{" "}
                  {s.requested_utc.slice(11, 16)} UTC
                </small>
              </div>
              <div className="prob">
                <strong>
                  {probability(s.prob).slice(0, -1)}
                  <span>%</span>
                </strong>
                <span className={"tag " + s.tier}>
                  <i />
                  {s.tier === "HIGH"
                    ? "High risk"
                    : s.tier === "LOW"
                      ? "Low risk"
                      : "Watch"}
                </span>
              </div>
              <div
                className="scale"
                style={{
                  gridTemplateColumns:
                    model.watch_band[0] +
                    "fr " +
                    (model.watch_band[1] - model.watch_band[0]) +
                    "fr " +
                    (1 - model.watch_band[1]) +
                    "fr",
                }}
              >
                <div />
                <div />
                <div />
                <b style={{ left: percent(s.prob) }} />
              </div>
              <div className="row ticks">
                <span>0%</span>
                <span>100%</span>
              </div>
              <small>At least one reported discovery · {range(s.date)}</small>
              <div className={"quality" + (s.missing.length ? " partial" : "")}>
                <strong>
                  {s.features - s.missing.length} of {s.features} inputs
                  available
                </strong>
                <span>
                  {s.proxy_features.length} estimated Daymet fields ·{" "}
                  {s.missing.length} imputed
                </span>
              </div>
            </section>
            <section>
              <div className="row">
                <h3>NASA POWER</h3>
                <span className="muted">{short(s.input_end, true)}</span>
              </div>
              <div className="weather">
                {[
                  [Thermometer, "Max temp", weather.temp_c, "°C"],
                  [Wind, "Wind speed", weather.wind_ms, " m/s"],
                  [Droplets, "Humidity", weather.humidity_pct, "%"],
                  [CloudRain, "Precipitation", weather.precip_mm, " mm"],
                ].map(([Icon, label, value, unit]) => (
                  <div key={label}>
                    <Icon />
                    <div>
                      <small>{label}</small>
                      <b>{value.toFixed(1) + unit}</b>
                    </div>
                  </div>
                ))}
              </div>
              <small className="coverage">
                30 UTC days · {short(s.input_start)} –{" "}
                {short(s.input_end, true)} · {s.weather_age_days}{" "}
                {s.weather_age_days === 1 ? "day" : "days"} behind
              </small>
            </section>
            <section className="feeds">
              <div className="row">
                <h3>Input sources</h3>
                <button className="restore" onClick={() => forecast(true)}>
                  Refresh live data
                </button>
              </div>
              <div className="row">
                <span>Daymet equivalents</span>
                <b>{s.proxy_features.length} of 27</b>
              </div>
              <div className="row">
                <span>ECMWF snow water</span>
                <b>{s.snow_days} days</b>
              </div>
              <div className="row">
                <span>USDM drought · {short(s.drought_date)}</span>
                <b>{percent(s.drought_fraction)} D1+</b>
              </div>
              <div className="row">
                <span>WFIGS reports · 30 days</span>
                <b>{s.incidents_30}</b>
              </div>
              <div className="row">
                <span>Imputed features</span>
                <b>
                  {s.missing.length} of {s.features}
                </b>
              </div>
              {Object.entries(s.solar_sources).map(
                ([source, days]) =>
                  days > 0 && (
                    <div className="row" key={source}>
                      <span>Solar · {source}</span>
                      <b>
                        {days} {days === 1 ? "day" : "days"}
                      </b>
                    </div>
                  ),
              )}
              <details>
                <summary>Input details</summary>
                <p>
                  Requested {short(s.requested_utc.slice(0, 10), true)} at{" "}
                  {s.requested_utc.slice(11, 16)} UTC. Cached for up to three
                  hours.
                </p>
                <p>
                  Temperature, precipitation and dew point come from NASA POWER.
                  Solar radiation and daylight determine the estimated daytime
                  flux.{" "}
                  <a
                    href="https://open-meteo.com/en/docs/ecmwf-api"
                    target="_blank"
                    rel="noreferrer"
                  >
                    ECMWF via Open-Meteo
                  </a>{" "}
                  provides snow water equivalent. Land cover, terrain and
                  historical seasonal rates stay fixed.
                </p>
                <p>
                  Same inputs with the earlier missing Daymet treatment:{" "}
                  {probability(s.imputed_baseline)}. A score change does not
                  establish improved accuracy.
                </p>
                {s.missing.length > 0 && (
                  <small>Missing values use training medians</small>
                )}
                <a
                  download={"Ember-inputs-" + id + "-" + s.date + ".json"}
                  href={
                    "data:application/json;charset=utf-8," +
                    encodeURIComponent(JSON.stringify(s, null, 2))
                  }
                >
                  Download all 159 inputs
                </a>
                <ul>
                  {s.missing.map((n) => (
                    <li key={n}>{n}</li>
                  ))}
                </ul>
              </details>
            </section>
          </>
        ) : (
          <section className="feeds intro">
            <h3>{running ? "Checking live sources" : "How it works"}</h3>
            <p>
              {running
                ? "The server allows up to 60 seconds. You can cancel or select another cell at any time."
                : "Choose a marker or search by state. Ember sends the selected area to public data providers. Only the selected cell gets a score."}
            </p>
            {checks.map(([key, label, note]) => (
              <div className="row" key={key}>
                <span>{label}</span>
                {running ? (
                  <b
                    className="sourceState"
                    data-state={stages[key] || "Waiting"}
                  >
                    {["Checked", "30 days"].includes(stages[key]) && (
                      <Check size={14} />
                    )}
                    {stages[key] || "Waiting"}
                  </b>
                ) : (
                  <b>{note}</b>
                )}
              </div>
            ))}
          </section>
        )}
        <section className="caution">
          <Info size={17} />
          <div>
            <h3>Research use only</h3>
            <p>
              Live accuracy is unknown. Daymet values are estimated and WFIGS
              reports differ from the training records. Do not use for emergency
              decisions.
            </p>
          </div>
        </section>
      </aside>
    </main>
  );
}
