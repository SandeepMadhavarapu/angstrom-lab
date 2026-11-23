// Checks the browser port against values computed by the Python package.
// Run from the repo root:  node demo/check_physics.mjs  (expects demo/reference.json)
import { readFileSync } from "node:fs";
import { modelG, fitSweep, temperature } from "./physics.js";

const ref = JSON.parse(readFileSync(new URL("./reference.json", import.meta.url)));
let worst = 0;
for (const c of ref.model_g) {
  const g = modelG(c.omega, c.alpha, c.m, c.geo, c.log_gain);
  worst = Math.max(worst, Math.abs(g.re - c.re) / Math.abs(c.re), Math.abs(g.im - c.im) / Math.abs(c.im));
}
console.log(`modelG: worst relative difference ${worst.toExponential(2)}`);

for (const c of ref.temperature) {
  const T = temperature(c.x, c.t, c.period, c.rod, c.harmonics);
  const d = Math.abs(T - c.T);
  if (d > 1e-9) throw new Error(`temperature mismatch ${T} vs ${c.T}`);
}
console.log("temperature: matches");

for (const c of ref.fits) {
  const pts = c.points.map((p) => ({ frequency: p.f, omega: 2 * Math.PI * p.f, g: { re: p.re, im: p.im }, sigma: p.sigma }));
  const fit = fitSweep(pts, c.geo, { fitGain: c.fit_gain });
  const dA = Math.abs(fit.alpha / c.alpha - 1);
  const dS = Math.abs(fit.alphaStd / c.alpha_std - 1);
  console.log(`${c.name}: alpha diff ${dA.toExponential(2)}, std diff ${dS.toExponential(2)}, chi2 js ${fit.chi2.toFixed(3)} py ${c.chi2.toFixed(3)}, ok js ${fit.modelOk} py ${c.model_ok}`);
  if (dA > 1e-5 || (c.alpha_std != null && dS > 1e-3) || fit.modelOk !== c.model_ok) {
    throw new Error(`fit mismatch in ${c.name}`);
  }
}
if (worst > 1e-9) throw new Error("modelG mismatch");
console.log("ALL MATCH");
