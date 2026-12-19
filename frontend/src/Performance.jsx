import React from "react";
import { Cpu } from "lucide-react";
import { fmt, percent } from "./shared";

// Metrics come from the locked test run, regardless of the local archive size.
export default function Performance({ model }) {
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
