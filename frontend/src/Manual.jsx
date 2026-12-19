import React, { useEffect, useRef, useState } from "react";
import { ArrowRight, RotateCcw, SlidersHorizontal } from "lucide-react";
import Risk from "./Risk";
import { probability, short, range } from "./shared";

const fields = [
  ["temp_c", "Max temp", "°C", -90, 65],
  ["min_c", "Min temp", "°C", -95, 60],
  ["humidity_pct", "Humidity", "%", 0, 100],
  ["wind_ms", "Wind speed", "m/s", 0, 100],
  ["precip_mm", "Precipitation", "mm", 0, 2000],
  ["solar_mj", "Solar energy", "MJ/m²", 0, 60],
];
function initial(row) {
  return Object.fromEntries(
    fields.map(([k]) => [k, String(+row.original[k].toFixed(3))]),
  );
}
export default function Manual({ cell, live, model, referenceDate, onScore }) {
  const [source, setSource] = useState(live ? "live" : "archive");
  const [date, setDate] = useState(referenceDate);
  const [base, setBase] = useState(null),
    [values, setValues] = useState({});
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(""),
    [result, setResult] = useState(null);
  const controller = useRef(null);
  const activeDate = source === "live" ? live?.date : date;
  async function submit(conditions) {
    controller.current?.abort();
    const ac = new AbortController();
    controller.current = ac;
    setBusy(true);
    setError("");
    setResult(null);
    onScore(null);
    try {
      const res = await fetch("/api/manual/" + encodeURIComponent(cell.id), {
        method: "POST",
        signal: ac.signal,
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          source,
          date: activeDate,
          snapshot: source === "live" ? live?.requested_utc : null,
          conditions,
        }),
      });
      const row = await res.json();
      if (!res.ok)
        throw Error(
          typeof row.detail === "string"
            ? row.detail
            : "Check the weather inputs and try again.",
        );
      if (ac.signal.aborted) return;
      if (conditions) {
        setResult(row);
        onScore(row);
      } else {
        setBase(row);
        setValues(initial(row));
      }
    } catch (e) {
      if (!ac.signal.aborted) setError(e.message);
    } finally {
      if (!ac.signal.aborted) setBusy(false);
    }
  }
  useEffect(() => {
    setBase(null);
    setResult(null);
    onScore(null);
    if (
      activeDate &&
      activeDate >= model.start &&
      (source === "live" || activeDate <= model.end)
    )
      submit(null);
    else setError("Choose an available date.");
    return () => controller.current?.abort();
  }, [source, activeDate, cell.id]);
  function clear() {
    setResult(null);
    setError("");
    onScore(null);
  }
  function run(e) {
    e.preventDefault();
    const defaults = initial(base);
    // Restore unedited inputs at full precision instead of scoring rounded display values.
    const conditions = Object.fromEntries(
      fields.map(([k]) => [
        k,
        Number(values[k]) === Number(defaults[k])
          ? base.original[k]
          : Number(values[k]),
      ]),
    );
    if (conditions.temp_c < conditions.min_c) {
      setError("Minimum temperature exceeds the maximum.");
      return;
    }
    submit(conditions);
  }
  const delta = result ? (result.prob - result.baseline) * 100 : 0;
  return (
    <div className="manual">
      <div className="contextPicker">
        <div className="row">
          <b>Base conditions</b>
          {live ? (
            <select
              aria-label="Base conditions"
              value={source}
              onChange={(e) => setSource(e.target.value)}
            >
              <option value="live">Latest live run</option>
              <option value="archive">Archive</option>
            </select>
          ) : (
            <span>Archive · offline</span>
          )}
        </div>
        {source === "archive" ? (
          <label className="row">
            Window start
            <input
              type="date"
              aria-label="Scenario window start"
              min={model.start}
              max={model.end}
              value={date}
              onChange={(e) => setDate(e.target.value)}
            />
          </label>
        ) : (
          <small>{range(live.date)} · Live inputs</small>
        )}
      </div>
      {error && <p role="alert">{error}</p>}
      {base ? (
        <form onSubmit={run}>
          <div className="row">
            <h3>Weather on {short(base.input_end, true)}</h3>
            <button
              className="restore"
              type="button"
              disabled={busy}
              onClick={() => {
                clear();
                setValues(initial(base));
              }}
            >
              <RotateCcw size={13} /> Reset
            </button>
          </div>
          <div className="inputs">
            {fields.map(([k, title, unit, min, max]) => (
              <label key={k}>
                {title}
                <div>
                  <input
                    aria-label={title}
                    type="number"
                    required
                    step="any"
                    min={min}
                    max={max}
                    disabled={busy}
                    value={values[k]}
                    onChange={(e) => {
                      clear();
                      setValues({ ...values, [k]: e.target.value });
                    }}
                  />
                  <span>{unit}</span>
                </div>
              </label>
            ))}
          </div>
          <button type="submit" className="runForecast" disabled={busy}>
            <SlidersHorizontal size={17} />
            {busy ? "Computing…" : "Run scenario"}
            <ArrowRight size={17} />
          </button>
          <div className="comparison" aria-live="polite">
            <div>
              <small>Original</small>
              <strong>{probability(base.baseline)}</strong>
            </div>
            <div>
              <small>Scenario</small>
              <strong>{result ? probability(result.prob) : "—"}</strong>
            </div>
            <div>
              <small>Change</small>
              <b>
                {result
                  ? (delta > 0 ? "+" : "") + delta.toFixed(2) + " pp"
                  : "—"}
              </b>
            </div>
          </div>
          {result && (
            <div className="row">
              <Risk tier={result.tier} />
              <small>{result.changed.length} of 6 inputs changed</small>
            </div>
          )}
          <p>
            Only the input day changes. Ember updates affected weather averages
            and estimates related moisture values. Terrain, drought and fire
            history stay fixed.
          </p>
          <small>
            What-if scenario only.{" "}
            {source === "archive"
              ? "Run a live forecast first to use recent conditions."
              : "Based on the selected live snapshot."}
          </small>
        </form>
      ) : (
        busy && <p>Loading base conditions…</p>
      )}
    </div>
  );
}
