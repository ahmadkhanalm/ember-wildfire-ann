import React, {
  useState,
  useMemo,
  useEffect,
  useRef,
  useLayoutEffect,
} from "react";
import { geoAlbers, geoConicEqualArea, geoPath } from "d3-geo";
import {
  Search,
  Plus,
  Minus,
  Maximize,
  ChevronDown,
  MapPin,
  X,
  Globe2,
  Radio,
  SlidersHorizontal,
  History,
  ChartSpline,
  CircleDashed,
} from "lucide-react";
import { RiskIcon } from "./Risk";
import { region, colors, titles, coord, probability } from "./shared";

const W = 1600,
  H = 1250;
const basemaps = {};
function projection(zone) {
  if (zone === "US") return geoAlbers().scale(1120).translate([800, 625]);
  return geoConicEqualArea()
    .rotate(zone === "AK" ? [154, 0] : [166.5, 0])
    .center(zone === "AK" ? [0, 61.5] : [0, 23.8])
    .parallels(zone === "AK" ? [55, 65] : [18, 22])
    .scale(zone === "AK" ? 1470 : 2290)
    .translate([800, 625]);
}
// Inverse-project the local geographic raster once per region. Interpolate
// along each scanline to keep projection work out of the pan/zoom loop.
let raster;
function terrain(zone, proj) {
  if (basemaps[zone]) return basemaps[zone];
  raster ??= new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => {
      const c = document.createElement("canvas");
      c.width = image.width;
      c.height = image.height;
      const ctx = c.getContext("2d");
      ctx.drawImage(image, 0, 0);
      resolve(ctx.getImageData(0, 0, c.width, c.height));
    };
    image.onerror = reject;
    image.src = "/terrain.webp";
  });
  return (basemaps[zone] = raster.then((src) => {
    const c = document.createElement("canvas");
    c.width = W * 2;
    c.height = H * 2;
    const ctx = c.getContext("2d"),
      dst = ctx.createImageData(c.width, c.height);
    const input = new Uint32Array(src.data.buffer),
      out = new Uint32Array(dst.data.buffer);
    function xy(x, y) {
      let [lon, lat] = proj.invert([x / 2, y / 2]);
      if (lon > 0) lon -= 360;
      return [(lon + 190) * 45, (85 - lat) * 45];
    }
    for (let y = 0; y < c.height; y++) {
      let [u, v] = xy(0, y);
      for (let x = 0; x < c.width; x += 16) {
        const [a, b] = xy(x + 16, y),
          du = (a - u) / 16,
          dv = (b - v) / 16;
        for (let j = 0; j < 16; j++) {
          if (u >= 0 && u < src.width && v >= 0 && v < src.height) {
            out[y * c.width + x + j] = input[(v | 0) * src.width + (u | 0)];
            // Fade into the ocean color at the edge of the antimeridian crop.
            if (u < 120)
              dst.data[(y * c.width + x + j) * 4 + 3] = (255 * u) / 120;
          }
          u += du;
          v += dv;
        }
        u = a;
        v = b;
      }
    }
    ctx.putImageData(dst, 0, 0);
    return c;
  }));
}
function SearchBox({ cells, names, onPick, live }) {
  const [q, setQ] = useState(""),
    [open, setOpen] = useState(false);
  const query = q.trim().toLowerCase();
  const found = cells.filter((c) =>
    [c.id, names[c.state], coord(c)].some((v) =>
      v.toLowerCase().includes(query),
    ),
  );
  const results = found
    .sort(
      (a, b) =>
        Number(b.state.toLowerCase() === query) -
          Number(a.state.toLowerCase() === query) ||
        (b.prob ?? -1) - (a.prob ?? -1),
    )
    .slice(0, 40);
  function choose(c) {
    setOpen(false);
    setQ("");
    onPick(c, true);
  }
  return (
    <div
      className="search floating"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
      }}
    >
      <Search size={18} />
      <input
        aria-label="Search by state or grid cell"
        value={q}
        placeholder="Search state or grid cell"
        onFocus={() => setOpen(true)}
        onClick={() => setOpen(true)}
        onChange={(e) => {
          setOpen(true);
          setQ(e.target.value);
        }}
        onKeyDown={(e) => {
          if (e.key === "Escape") setOpen(false);
          if (e.key === "Enter" && results.length) choose(results[0]);
        }}
      />
      {open && (
        <>
          <button
            aria-label="Close search"
            onClick={() => {
              setQ("");
              setOpen(false);
            }}
          >
            <X size={16} />
          </button>
          <div className="results floating">
            <small>
              {results.length
                ? live
                  ? "Select a grid cell"
                  : "Highest risk matches"
                : "No matching cells for this date"}
            </small>
            {results.map((c) => (
              <button key={c.id} onClick={() => choose(c)}>
                <MapPin size={16} />
                <span>
                  {names[c.state]}
                  <small>
                    {c.id} · {coord(c)}
                  </small>
                </span>
                <b>{c.prob == null ? "" : probability(c.prob)}</b>
              </button>
            ))}
          </div>
        </>
      )}
    </div>
  );
}
const reset = { x: 0, y: 0, k: 1 };
export default function MapView({
  geo,
  names,
  cells,
  current,
  onPick,
  live = false,
  manual = false,
}) {
  const [zone, setZone] = useState(region(current)),
    [view, setView] = useState(reset),
    [mode, setMode] = useState("Risk"),
    [hover, setHover] = useState(null);
  const wrap = useRef(),
    canvas = useRef(),
    drag = useRef(),
    [size, resize] = useState([900, 700]);
  const [w, h] = size,
    scale = Math.max(0.18, Math.min(w / 1060, (h - 90) / 635)),
    s = view.k * scale;
  const proj = useMemo(() => projection(zone), [zone]);
  const path = useMemo(() => geoPath(proj), [proj]);
  const shapes = useMemo(
    () =>
      geo.features
        .filter((g) => region(g.properties) === zone)
        .map((g) => ({
          id: g.properties.state,
          d: path(g),
          pos:
            g.properties.state === "ME" ? proj([-69, 45.4]) : path.centroid(g),
        })),
    [geo, zone],
  );
  const points = useMemo(
    () =>
      cells
        .filter((c) => region(c) === zone)
        .map((c) => ({ ...c, pos: proj([c.lon, c.lat]) })),
    [cells, zone],
  );
  const active = points.find((c) => c.id === current.id);
  const priorScale = useRef(scale);
  useLayoutEffect(() => {
    const ratio = scale / priorScale.current;
    priorScale.current = scale;
    if (ratio !== 1) setView((v) => ({ ...v, x: v.x * ratio, y: v.y * ratio }));
  }, [scale]);
  useLayoutEffect(() => {
    const ro = new ResizeObserver(([e]) =>
      resize([e.contentRect.width, e.contentRect.height]),
    );
    ro.observe(wrap.current);
    return () => ro.disconnect();
  }, []);
  useEffect(() => {
    let alive = true;
    const ctx = canvas.current.getContext("2d");
    ctx.clearRect(0, 0, W * 2, H * 2);
    terrain(zone, proj).then((c) => {
      if (alive) ctx.drawImage(c, 0, 0);
    });
    return () => {
      alive = false;
    };
  }, [zone, proj]);
  function zoom(factor, px = 0, py = 0) {
    setView((v) => {
      const k = Math.max(1, Math.min(6, v.k * factor));
      return k === 1
        ? reset
        : { x: px + ((v.x - px) * k) / v.k, y: py + ((v.y - py) * k) / v.k, k };
    });
  }
  function pick(c, focus = false) {
    setHover(null);
    onPick(c);
    const z = region(c);
    if (focus || zone !== z) {
      const [x, y] = projection(z)([c.lon, c.lat]);
      setZone(z);
      setView({
        x: (W / 2 - x) * 2.1 * scale,
        y: (H / 2 - y) * 2.1 * scale,
        k: 2.1,
      });
    }
  }
  function changeZone(z) {
    setZone(z);
    setView(reset);
    setHover(null);
    onPick(
      cells
        .filter((c) => region(c) === z)
        .sort((a, b) => (b.prob ?? -1) - (a.prob ?? -1))[0],
    );
  }
  const left = w / 2 + view.x - (W * s) / 2,
    top = h / 2 + view.y - (H * s) / 2;
  const px = (p) => p[0] * s + left,
    py = (p) => p[1] * s + top;
  const label = points.find((c) => c.id === hover?.id) || active;
  const observed = mode === "Reports";
  const line = live
    ? {
        Unscored: "#668089",
        Low: colors.LOW,
        Watch: colors.WATCH,
        High: colors.HIGH,
      }
    : observed
      ? { Reported: "#e05430", "No report": "#788591" }
      : { Low: colors.LOW, Watch: colors.WATCH, High: colors.HIGH };
  const radius = (c) =>
    Math.max(
      2.1,
      Math.min(
        8,
        (c.prob == null
          ? 4.5
          : observed
            ? c.actual
              ? 6.5
              : 3
            : 3 + 4 * c.prob) *
          scale *
          Math.sqrt(view.k),
      ),
    );
  return (
    <section ref={wrap} className="map" aria-label="Interactive wildfire map">
      <div
        className="terrain"
        style={{
          transform: "translate(" + left + "px," + top + "px) scale(" + s + ")",
        }}
      >
        <canvas
          ref={canvas}
          width={2 * W}
          height={2 * H}
          style={{ width: W, height: H }}
        />
      </div>
      <svg
        className="plot"
        width="100%"
        height="100%"
        style={{
          touchAction: view.k === 1 ? "pan-y" : "none",
          cursor: view.k > 1 ? "grab" : "default",
        }}
        onPointerDown={(e) => {
          drag.current = [e.clientX, e.clientY, view, false];
        }}
        onPointerMove={(e) => {
          if (!drag.current || !e.buttons) return;
          const [x, y, v] = drag.current,
            dx = e.clientX - x,
            dy = e.clientY - y;
          if (Math.hypot(dx, dy) < 5) return;
          drag.current[3] = true;
          if (v.k === 1) return;
          e.currentTarget.setPointerCapture(e.pointerId);
          setHover(null);
          const clamp = (n, b) => Math.max(-b, Math.min(n, b));
          setView({
            ...v,
            x: clamp(v.x + dx, 510 * s),
            y: clamp(v.y + dy, 320 * s),
          });
        }}
        onPointerCancel={() => (drag.current = null)}
        onWheel={(e) => {
          const b = wrap.current.getBoundingClientRect();
          zoom(
            e.deltaY > 0 ? 0.82 : 1.22,
            e.clientX - b.left - w / 2,
            e.clientY - b.top - h / 2,
          );
        }}
      >
        <g transform={"translate(" + left + "," + top + ") scale(" + s + ")"}>
          {shapes.map((g) => (
            <path
              key={g.id}
              d={g.d}
              className="border"
              vectorEffect="non-scaling-stroke"
            />
          ))}
        </g>
        {points.map((c) => (
          <circle
            key={c.id}
            className="marker"
            cx={px(c.pos)}
            cy={py(c.pos)}
            r={radius(c)}
            fill={
              observed
                ? c.actual
                  ? line.Reported
                  : line["No report"]
                : (colors[c.tier] ?? "#668089")
            }
            fillOpacity={
              observed ? (c.actual ? 0.94 : 0.5) : 0.65 + 0.32 * (c.prob ?? 0)
            }
            onPointerEnter={(e) => {
              if (e.pointerType === "mouse") setHover(c);
            }}
            onPointerLeave={() => setHover(null)}
            onClick={() => {
              if (!drag.current?.[3]) pick(c);
            }}
          />
        ))}
        {zone === "US" &&
          shapes
            .filter(
              (g) =>
                !["MA", "RI", "CT", "NH", "VT", "NJ", "DE", "MD"].includes(
                  g.id,
                ) || view.k > 2,
            )
            .map((g) => (
              <text
                key={g.id}
                x={px(g.pos)}
                y={py(g.pos)}
                className="state"
                textAnchor="middle"
              >
                {g.id}
              </text>
            ))}
        {active && (
          <g
            transform={
              "translate(" + px(active.pos) + "," + py(active.pos) + ")"
            }
            pointerEvents="none"
          >
            <circle
              r={w < 520 ? 9 : 14}
              stroke="#24302e"
              strokeWidth="2"
              fill="#fff"
            />
            <circle
              r={w < 520 ? 6 : 9.5}
              fill={
                observed
                  ? active.actual
                    ? line.Reported
                    : line["No report"]
                  : (colors[active.tier] ?? "#668089")
              }
            />
          </g>
        )}
      </svg>
      {label && px(label.pos) > 0 && px(label.pos) < w && (
        <div
          className="tooltip"
          style={{
            left: Math.max(76, Math.min(w - 76, px(label.pos))),
            top: py(label.pos) - 22,
          }}
        >
          {names[label.state]}{" "}
          <strong>
            {observed
              ? label.actual
                ? "Reported"
                : "No report"
              : label.prob == null
                ? label.id
                : probability(label.prob)}
          </strong>
        </div>
      )}
      <div className="mapTop">
        <SearchBox live={live} cells={cells} names={names} onPick={pick} />
        {live ? (
          <span className="liveBadge floating">
            {manual ? (
              <SlidersHorizontal size={16} aria-hidden="true" />
            ) : (
              <Radio size={17} aria-hidden="true" />
            )}
            {manual ? "Manual scenario" : "Live inputs"}
          </span>
        ) : (
          <div className="modes floating">
            {["Risk", "Reports"].map((m) => (
              <button
                key={m}
                aria-pressed={m === mode}
                onClick={() => {
                  setMode(m);
                  setHover(null);
                }}
              >
                {m === "Risk" ? (
                  <ChartSpline size={16} aria-hidden="true" />
                ) : (
                  <History size={16} aria-hidden="true" />
                )}
                {m === "Risk" ? "Predicted" : "Observed"}
              </button>
            ))}
          </div>
        )}
      </div>
      <div className="controls floating">
        <button
          aria-label="Zoom in"
          title="Zoom in"
          disabled={view.k === 6}
          onClick={() => zoom(1.45)}
        >
          <Plus />
        </button>
        <button
          aria-label="Zoom out"
          title="Zoom out"
          disabled={view.k === 1}
          onClick={() => zoom(1 / 1.45)}
        >
          <Minus />
        </button>
        <button
          aria-label="Reset map"
          title="Reset map"
          onClick={() => setView(reset)}
        >
          <Maximize size={17} />
        </button>
      </div>
      <div className="mapBottom">
        <div className="legend floating">
          {!live && <b>{observed ? "Discovery" : "Risk level"}</b>}
          {Object.entries(line).map(([l, color]) => (
            <span key={l}>
              {observed ? (
                <i style={{ background: color }} aria-hidden="true" />
              ) : l === "Unscored" ? (
                <CircleDashed size={14} color={color} aria-hidden="true" />
              ) : (
                <RiskIcon tier={l.toUpperCase()} size={16} />
              )}
              {l}
            </span>
          ))}
        </div>
        <label className="regions floating">
          <Globe2 size={16} />
          {titles[zone]}
          <ChevronDown size={15} />
          <select
            aria-label="Map region"
            value={zone}
            onChange={(e) => changeZone(e.target.value)}
          >
            {Object.entries(titles).map(([z, v]) => (
              <option key={z} value={z}>
                {v}
              </option>
            ))}
          </select>
        </label>
      </div>
    </section>
  );
}
