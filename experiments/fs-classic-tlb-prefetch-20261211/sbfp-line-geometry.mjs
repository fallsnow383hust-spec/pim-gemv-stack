// Use the accepted native Qwen2.5-32B first-layer matrix layout.
// This counts matrix VPNs grouped by PTE line within one PIM command.
// It models no cache, predictor, or timing.
const KiB = 1024;
const pageBytes = 4 * KiB;
const ptesPerLine = 8;
const tile = 32;
const matrixOffset = 1984;
const projections = [
  ["attn_q", 5120, 5120],
  ["attn_k", 5120, 1024],
  ["attn_v", 5120, 1024],
  ["attn_output", 5120, 5120],
  ["ffn_gate", 5120, 27648],
  ["ffn_up", 5120, 27648],
  ["ffn_down", 27648, 5120],
];

function countProjection(reduction, output, basePhase) {
  let commands = 0;
  let matrixPages = 0;
  let distinctLeafLines = 0;
  const matrix = basePhase * pageBytes + matrixOffset;
  const columnStride = 2 * reduction;
  // Omit m=0. The guest advances m and the column tile by 32 each time.
  for (let m = tile; m < reduction; m += tile) {
    for (let c = 0; c < output; c += tile) {
      const pages = new Set();
      for (let column = c; column < c + tile; ++column) {
        const start = matrix + column * columnStride + 2 * m;
        const end = start + 2 * tile - 1;
        for (let page = Math.floor(start / pageBytes);
             page <= Math.floor(end / pageBytes); ++page) {
          pages.add(page);
        }
      }
      commands += 1;
      matrixPages += pages.size;
      distinctLeafLines += new Set(
        [...pages].map(page => Math.floor(page / ptesPerLine)),
      ).size;
    }
  }
  return { commands, matrixPages, distinctLeafLines };
}

const rows = projections.map(([projection, reduction, output]) => {
  // The archived manifest records only the offset within the page.
  // Enumerate all eight possible first VPNs modulo the PTE line width.
  const phases = Array.from({ length: ptesPerLine }, (_, phase) =>
    countProjection(reduction, output, phase));
  const { commands, matrixPages } = phases[0];
  const lineCounts = phases.map(phase => phase.distinctLeafLines);
  return {
    projection, reduction, output, commands, matrixPages,
    sameLinePeersMin: matrixPages - Math.max(...lineCounts),
    sameLinePeersMax: matrixPages - Math.min(...lineCounts),
  };
});
const sum = key => rows.reduce((n, row) => n + row[key], 0);
const all = {
  commands: sum("commands"),
  matrixPages: sum("matrixPages"),
  sameLinePeersMin: sum("sameLinePeersMin"),
  sameLinePeersMax: sum("sameLinePeersMax"),
};
console.log(JSON.stringify({ matrixOffset, rows, all }, null, 2));
