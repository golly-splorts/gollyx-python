#!/usr/bin/env node
// Generate tests/fixtures_hex.py from the Hex Cup site simulator (hex_life.js), so HexGOL is tested against the
// engine that replays games on the site.
// Usage: node scripts/make_hex_fixtures.js <path to hex_life.js> [--write]   (prints a summary without --write)
'use strict';
const fs = require('fs');
const path = require('path');
const vm = require('vm');

const FIXTURE_FILE = path.join(__dirname, '..', 'tests', 'fixtures_hex.py');
const STEPS = 300;
const MAX_GEN = 20000;

// [name, columns, rows, B, S, C, fill per team, seed, full game]
const BOARDS = [
  ['hex-60x40-b2s345c4', 60, 40, [2], [3, 4, 5], 4, 0.25, 11, false],
  ['hex-61x42-b23s23c14', 61, 42, [2, 3], [2, 3], 14, 0.2, 12, false],
  ['hex-7x6-b2s23c8', 7, 6, [2], [2, 3], 8, 0.3, 13, false],
  ['hex-33x20-b2s23c12', 33, 20, [2], [2, 3], 12, 0.2, 14, false],
  ['hex-120x100-b23s23c14-a', 120, 100, [2, 3], [2, 3], 14, 0.2, 21, true],
  ['hex-120x100-b23s23c14-b', 120, 100, [2, 3], [2, 3], 14, 0.2, 22, true],
  ['hex-120x100-b2s23c8', 120, 100, [2], [2, 3], 8, 0.2, 23, true],
];

function loadGOL(file) {
  let src = fs.readFileSync(file, 'utf8');
  if (!src.includes('var GOL = {')) throw new Error(`${file}: "var GOL = {" not found`);
  src = src.replace('var GOL = {', 'var GOL = globalThis.__GOL = {');
  const ctx2d = {
    fillStyle: '#000000',
    createImageData: (w, h) => ({ width: w, height: h, data: new Uint8ClampedArray(w * h * 4) }),
    putImageData() {}, fillRect() {},
  };
  const canvasEl = {
    width: 0, height: 0, getContext: () => ctx2d, addEventListener() {},
    setAttribute(k, v) { this[k] = +v; },
    getBoundingClientRect() { return { left: 0, top: 0, width: this.width, height: this.height }; },
  };
  const stubEl = () => ({ innerHTML: '', style: {}, classList: { add() {}, remove() {} }, remove() {}, value: 2, clientWidth: 1140 });
  const els = {};
  const sandbox = {
    window: { addEventListener() {}, location: { href: 'http://localhost/simulator/index.html' }, innerWidth: 1200 },
    document: {
      getElementById: (id) => (id === 'canvas' ? canvasEl : (els[id] = els[id] || stubEl())),
      getElementsByClassName: () => [], addEventListener() {}, body: { addEventListener() {} },
    },
    navigator: { userAgent: 'node' },
    getBaseApiUrl: () => '', getBaseUIUrl: () => '', getMapsApiUrl: () => '',
    jsonParse: JSON.parse, console, setTimeout,
  };
  sandbox.globalThis = sandbox;
  vm.createContext(sandbox);
  vm.runInContext(src, sandbox, { filename: file });
  return sandbox.__GOL;
}

// Seeded generator (mulberry32), so the boards are the same on every run
function rng(seed) {
  return () => {
    seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

// Random board: each cell is team 1, team 2 or empty; returns the two patterns in [{"y": [x, ...]}, ...] form
function randomBoard(cols, rows, fill, seed) {
  const r = rng(seed);
  const teams = [{}, {}];
  for (let y = 0; y < rows; y++) for (let x = 0; x < cols; x++) {
    const u = r();
    const t = u < fill ? 0 : u < 2 * fill ? 1 : -1;
    if (t >= 0) (teams[t][y] = teams[t][y] || []).push(x);
  }
  return teams.map((rowsMap) => JSON.stringify(Object.keys(rowsMap).map((y) => ({ [y]: rowsMap[y] }))));
}

// Run one board the way the simulator page does: one generation, then the victory check
function run(GOL, board) {
  const [name, cols, rows, b, s, c, fill, seed, full] = board;
  const [s1, s2] = randomBoard(cols, rows, fill, seed);
  GOL.columns = cols; GOL.rows = rows;
  GOL.ruleParams.b = b; GOL.ruleParams.s = s; GOL.ruleParams.c = c;
  GOL.listLife.init(); GOL.listLife.initBuffers();
  [s1, s2].forEach((pat, k) => {
    for (const row of JSON.parse(pat)) for (const y in row) for (const x of row[y]) {
      if (!GOL.listLife.isAlive(x, +y)) GOL.listLife.addAliveCell(x, +y, k + 1);
    }
  });
  GOL.generation = 0; GOL.foundVictor = false; GOL.whoWon = 0; GOL.zeroStart = false; GOL.running = true;
  GOL.runningAvgWindow = new Array(GOL.ruleParams.runningAvgMaxDim).fill(0);
  GOL.runningAvgLast3 = [0, 0, 0];
  GOL.handlers.buttons.run = () => {};
  const counts = [];
  const limit = full ? MAX_GEN : STEPS;
  while (GOL.generation < limit && !GOL.foundVictor) {
    const lc = GOL.listLife.nextGeneration();
    GOL.generation++;
    if (full) GOL.checkForVictor(lc);
    if (!full || GOL.generation % 100 === 0 || GOL.foundVictor) counts.push([GOL.generation, lc.liveCellsColors.slice(0, 3)]);
  }
  return { name, cols, rows, b, s, c, s1, s2, full, counts, generation: GOL.generation, stopped: GOL.foundVictor };
}

function pyEntry(r) {
  const counts = r.counts.map(([g, cc]) => `            ${g}: [${cc.join(', ')}],`).join('\n');
  return [
    '    {',
    `        "name": "${r.name}",`,
    `        "kwargs": {"s1": '${r.s1}', "s2": '${r.s2}', "rows": ${r.rows}, "columns": ${r.cols}, ` +
      `"rule_b": [${r.b.join(', ')}], "rule_s": [${r.s.join(', ')}], "rule_c": ${r.c}},`,
    `        "full_game": ${r.full ? 'True' : 'False'},`,
    `        "generation": ${r.generation},`,
    '        "counts": {',
    counts,
    '        },',
    '    },',
  ].join('\n');
}

function main() {
  const args = process.argv.slice(2);
  const file = args.find((a) => !a.startsWith('--'));
  if (!file) { console.error('usage: node scripts/make_hex_fixtures.js <path to hex_life.js> [--write]'); process.exit(2); }
  const GOL = loadGOL(file);
  const results = BOARDS.map((b) => run(GOL, b));
  for (const r of results) {
    const last = r.counts[r.counts.length - 1];
    console.log(`${r.name}: ${r.full ? (r.stopped ? 'stopped' : 'capped') : 'stepped'} at generation ${r.generation}, counts ${last[1].join(' ')}`);
  }
  const text = [
    '# Generated by scripts/make_hex_fixtures.js from the Hex Cup simulator (hex_life.js); do not edit by hand.',
    '# Stepped boards list team 1, team 2 and referee counts every generation; full games list them every 100',
    '# generations and at the generation where the simulator stops.',
    'HEX_GAMES = [',
    results.map(pyEntry).join('\n'),
    ']',
    '',
  ].join('\n');
  if (args.includes('--write')) {
    fs.writeFileSync(FIXTURE_FILE, text);
    console.log(`wrote ${FIXTURE_FILE}`);
  } else {
    console.log(`dry run: add --write to write ${FIXTURE_FILE}`);
  }
}

main();
