import React, { useState, useEffect } from "react";
import { createRoot } from "react-dom/client";
import {
  Map as MapIcon,
  ChartNoAxesCombined,
  BookOpen,
  Radio,
  SlidersHorizontal,
  Cpu,
  Unplug,
  LoaderCircle,
} from "lucide-react";
import "@fontsource-variable/manrope";
import "./style.css";
import Live from "./Live";
import MapView from "./MapView";
import Panel from "./HistoricalPanel";
import Timeline from "./Timeline";
import Performance from "./Performance";
import Guide from "./Guide";
import { add, read } from "./shared";

function App() {
  const [model, setModel] = useState(),
    [geo, setGeo] = useState(),
    [names, setNames] = useState({});
  // The initial cell and date exist in both the portable and full archives.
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
  // The archive can have gaps. Keep the selected cell ID stable during playback.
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
