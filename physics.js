// Angstrom Lab demo: the same physics and fitting as the Python package,
// ported to the browser. Checked against Python by demo/check_physics.mjs.

// ---- complex numbers ----------------------------------------------------
export const C = (re, im = 0) => ({ re, im });
export const add = (a, b) => C(a.re + b.re, a.im + b.im);
export const sub = (a, b) => C(a.re - b.re, a.im - b.im);
export const mul = (a, b) => C(a.re * b.re - a.im * b.im, a.re * b.im + a.im * b.re);
export const scale = (a, s) => C(a.re * s, a.im * s);
export const div = (a, b) => {
  const d = b.re * b.re + b.im * b.im;
  return C((a.re * b.re + a.im * b.im) / d, (a.im * b.re - a.re * b.im) / d);
};
export const abs = (a) => Math.hypot(a.re, a.im);
export const arg = (a) => Math.atan2(a.im, a.re);
export const cexp = (a) => { const e = Math.exp(a.re); return C(e * Math.cos(a.im), e * Math.sin(a.im)); };
export const clog = (a) => C(Math.log(abs(a)), arg(a));
export const csqrt = (a) => {
  const r = abs(a);
  const re = Math.sqrt((r + a.re) / 2);
  const im = Math.sign(a.im || 1) * Math.sqrt(Math.max(0, (r - a.re) / 2));
  return C(re, im);
};
export const ccosh = (a) => C(Math.cosh(a.re) * Math.cos(a.im), Math.sinh(a.re) * Math.sin(a.im));

// ---- rod physics ----------------------------------------------------------
export function wavenumber(omega, alpha, m) {
  return csqrt(C(m * m, omega / alpha));
}

// Complex amplitude at x (metres) for unit drive. rodLength null = semi-infinite.
export function profile(x, omega, alpha, m, rodLength) {
  const k = wavenumber(omega, alpha, m);
  if (rodLength == null) return cexp(scale(k, -x));
  // cosh(k (L - x)) / cosh(k L), computed as a ratio of exponentials to stay finite
  // for long rods: cosh(z) = e^z (1 + e^{-2z}) / 2
  const z1 = scale(k, rodLength - x), z0 = scale(k, rodLength);
  const num = mul(cexp(z1), add(C(1), cexp(scale(z1, -2))));
  const den = mul(cexp(z0), add(C(1), cexp(scale(z0, -2))));
  return div(num, den);
}

// g = -ln(Theta(x2)/Theta(x1)) - ln(gain2): measured ln(A1/A2) + i * phase lag.
// Computed without a complex log of the ratio, so the phase is continuous past pi.
export function modelG(omega, alpha, m, geo, logGain = 0) {
  const k = wavenumber(omega, alpha, m);
  let g;
  if (geo.rodLength == null) {
    g = scale(k, geo.x2 - geo.x1);
  } else {
    // ln cosh(a) - ln cosh(b) = (a - b) + ln(1 + e^{-2a}) - ln(1 + e^{-2b})
    const a = scale(k, geo.rodLength - geo.x2), b = scale(k, geo.rodLength - geo.x1);
    const lc = add(sub(a, b), sub(clog(add(C(1), cexp(scale(a, -2)))), clog(add(C(1), cexp(scale(b, -2))))));
    g = scale(lc, -1);
  }
  return C(g.re - logGain, g.im);
}

export function angstromAlpha(omega, spacing, a, b) {
  return omega * spacing * spacing / (2 * a * b);
}

// Temperature rise at x and time t for a 0/1 square-wave heater (steady periodic state).
export function temperature(x, t, period, rod, harmonics = 25) {
  const w0 = 2 * Math.PI / period;
  let T = 0.5 * rod.drive * profile(x, 0, rod.alpha, rod.m, rod.rodLength).re;
  for (let n = 1; n <= harmonics; n += 2) {
    const th = profile(x, n * w0, rod.alpha, rod.m, rod.rodLength);
    const amp = rod.drive * 2 / (n * Math.PI);
    // amp * Re{-i * th * e^{i n w t}}
    const ph = n * w0 * t;
    T += amp * (th.re * Math.sin(ph) + th.im * Math.cos(ph));
  }
  return T;
}

// ---- random numbers ---------------------------------------------------------
export function rng(seed) {
  let s = seed >>> 0;
  const next = () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
  const normal = () => {
    const u = Math.max(next(), 1e-12), v = next();
    return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
  };
  return { next, normal };
}

// ---- simulated sweep at the lock-in output -----------------------------------
// Each frequency yields g with the noise a least-squares lock-in would report:
// var(Re Z) = var(Im Z) = 2 sigma^2 / N, propagated to ln Z2 - ln Z1.
export function simulateSweep(rod, geoTrue, opts, random) {
  const { periods, cycles = 6, sampleRate = 10, noise, gain2 = 1 } = opts;
  return periods.map((P) => {
    const omega = 2 * Math.PI / P;
    const g = modelG(omega, rod.alpha, rod.m, geoTrue, Math.log(gain2));
    const n = cycles * P * sampleRate;
    const amp1 = rod.drive * 2 / Math.PI * abs(profile(geoTrue.x1, omega, rod.alpha, rod.m, geoTrue.rodLength));
    const amp2 = gain2 * rod.drive * 2 / Math.PI * abs(profile(geoTrue.x2, omega, rod.alpha, rod.m, geoTrue.rodLength));
    const sz2 = 2 * noise * noise / n;
    const sigma = Math.sqrt(sz2 / (amp1 * amp1) + sz2 / (amp2 * amp2));
    return {
      frequency: 1 / P, omega,
      g: C(g.re + sigma * random.normal(), g.im + sigma * random.normal()),
      sigma,
    };
  });
}

// ---- fitting ------------------------------------------------------------------
function solve(A, b) { // Gaussian elimination with partial pivoting, small systems
  const n = b.length, M = A.map((r, i) => [...r, b[i]]);
  for (let c = 0; c < n; c++) {
    let p = c;
    for (let r = c + 1; r < n; r++) if (Math.abs(M[r][c]) > Math.abs(M[p][c])) p = r;
    [M[c], M[p]] = [M[p], M[c]];
    if (Math.abs(M[c][c]) < 1e-300) return null;
    for (let r = c + 1; r < n; r++) {
      const f = M[r][c] / M[c][c];
      for (let k = c; k <= n; k++) M[r][k] -= f * M[c][k];
    }
  }
  const x = new Array(n).fill(0);
  for (let r = n - 1; r >= 0; r--) {
    let s = M[r][n];
    for (let k = r + 1; k < n; k++) s -= M[r][k] * x[k];
    x[r] = s / M[r][r];
  }
  return x;
}

function inverse(A) {
  const n = A.length;
  const cols = [];
  for (let j = 0; j < n; j++) {
    const e = new Array(n).fill(0); e[j] = 1;
    const col = solve(A, e);
    if (!col) return null;
    cols.push(col);
  }
  return A.map((_, i) => cols.map((col) => col[i]));
}

// Wilson-Hilferty approximation to the 99th percentile of chi-squared.
export function chi2_99(dof) {
  const z = 2.3263;
  const h = 2 / (9 * dof);
  return dof * Math.pow(1 - h + z * Math.sqrt(h), 3);
}

export function fitSweep(points, geo, { fitGain = false } = {}) {
  const est = points.map((p) => angstromAlpha(p.omega, geo.x2 - geo.x1, p.g.re, p.g.im))
    .filter((a) => a > 0 && isFinite(a)).sort((a, b) => a - b);
  const alpha0 = est.length ? est[Math.floor(est.length / 2)] : 1e-5;
  const unpack = (th) => [Math.exp(th[0]), Math.exp(th[1]), fitGain ? th[2] : 0];
  const resid = (th) => {
    const [a, m, lg] = unpack(th);
    const r = [];
    for (const p of points) {
      const g = modelG(p.omega, a, m, geo, lg);
      r.push((p.g.re - g.re) / p.sigma, (p.g.im - g.im) / p.sigma);
    }
    return r;
  };
  const jac = (th, r0) => {
    const J = r0.map(() => new Array(th.length).fill(0));
    th.forEach((_, j) => {
      const h = 1e-6 * Math.max(1, Math.abs(th[j]));
      const t2 = th.slice(); t2[j] += h;
      const r1 = resid(t2);
      r1.forEach((v, i) => { J[i][j] = (v - r0[i]) / h; });
    });
    return J;
  };
  const normal = (J) => {
    const n = J[0].length;
    return Array.from({ length: n }, (_, i) => Array.from({ length: n }, (_, k) =>
      J.reduce((s, row) => s + row[i] * row[k], 0)));
  };
  const sumsq = (r) => r.reduce((s, v) => s + v * v, 0);

  function levenberg(theta0) {
    let theta = theta0, r = resid(theta), cost = sumsq(r), lambda = 1e-3;
    if (!isFinite(cost)) return null;
    for (let it = 0; it < 200; it++) {
      const J = jac(theta, r);
      const JTJ = normal(J);
      const JTr = JTJ.map((_, i) => J.reduce((s, row, q) => s + row[i] * r[q], 0));
      let improved = false, converged = false;
      for (let tries = 0; tries < 20; tries++) {
        const A = JTJ.map((row, i) => row.map((v, k) => v + (i === k ? lambda * (v || 1) : 0)));
        const step = solve(A, JTr.map((v) => -v));
        if (!step) { lambda *= 10; continue; }
        const t2 = theta.map((v, i) => v + step[i]);
        const r2 = resid(t2);
        const c2 = sumsq(r2);
        if (isFinite(c2) && c2 < cost) {
          converged = (cost - c2) / Math.max(cost, 1e-12) < 1e-12;
          theta = t2; r = r2; cost = c2; lambda = Math.max(lambda / 10, 1e-12); improved = true;
          break;
        }
        lambda *= 10;
      }
      if (!improved || converged) break;
    }
    return { theta, r, cost };
  }

  // Several starting points: the closed-form alpha0 can be far off (short rods,
  // gain errors), and a single start can settle in the wrong valley.
  let best = null;
  for (const fa of [1, 0.5, 2, 0.25, 4]) {
    for (const m0 of [1, 4, 12]) {
      const start = [Math.log(alpha0 * fa), Math.log(m0)];
      if (fitGain) start.push(0);
      const run = levenberg(start);
      if (run && (!best || run.cost < best.cost)) best = run;
    }
  }
  const cov = inverse(normal(jac(best.theta, best.r)));
  const [alpha, m, logGain] = unpack(best.theta);
  const dof = 2 * points.length - best.theta.length;
  const alphaStd = cov && cov[0][0] > 0 ? alpha * Math.sqrt(cov[0][0]) : NaN;
  return {
    alpha, alphaStd, m, logGain, chi2: best.cost, dof,
    reducedChi2: best.cost / dof,
    modelOk: best.cost <= chi2_99(dof),
  };
}
