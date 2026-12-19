import React, { useRef } from "react";
import {
  CalendarDays,
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
} from "lucide-react";
import { add, percent, range, short } from "./shared";

export default function Timeline({
  model,
  date,
  setDate,
  playing,
  setPlaying,
}) {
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
