import React, { useEffect, useRef } from "react";
import { X } from "lucide-react";
import Risk from "./Risk";
import { percent, short } from "./shared";

export default function Guide({ model, close }) {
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
