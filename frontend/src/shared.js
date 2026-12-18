export const percent = (p, d = 1) => (p * 100).toFixed(d) + "%";
export const probability = (p) =>
  p >= 0.9995 ? ">99.9%" : p < 0.0005 ? "<0.1%" : percent(p);
export const short = (s, year = false) =>
  new Date(s + "T00:00:00Z").toLocaleDateString("en-US", {
    timeZone: "UTC",
    month: "short",
    day: "numeric",
    year: year ? "numeric" : undefined,
  });
export const add = (s, n) =>
  new Date(Date.parse(s) + 86400000 * n).toISOString().slice(0, 10);
export const range = (s) => short(s) + " – " + short(add(s, 6), true);
export const coord = (c) =>
  c.lat.toFixed(2) +
  "° N, " +
  Math.abs(c.lon).toFixed(2) +
  "° " +
  (c.lon > 0 ? "E" : "W");
export const region = (c) => (["HI", "AK"].includes(c.state) ? c.state : "US");
export const titles = { US: "Contiguous US", AK: "Alaska", HI: "Hawaii" };
export const colors = { LOW: "#249878", WATCH: "#efa51d", HIGH: "#ed4c2d" };
export const fmt = (n) => n.toLocaleString("en-US");
export async function read(path, signal) {
  const r = await fetch(path, { signal });
  if (!r.ok) throw Error("Unable to load " + path);
  return r.json();
}
