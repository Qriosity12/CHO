// Shared D3 visual language for the v2 views (TiterStrip / FeedTree / OutcomeOrbit).
// Keeping the verdict cap, stress ramp, donut and palette here guarantees the three
// views read as one system (the genre rule: one consistent glyph vocabulary).
import * as d3 from 'd3'

export const PALETTE = ['#2563eb', '#db2777', '#059669', '#d97706', '#7c3aed', '#0891b2', '#dc2626', '#65a30d']

// metabolic-stress ramp (Lac+Amm index 0..1): green -> lime -> amber -> red
export const stressColor = d3.scaleLinear()
  .domain([0, 0.4, 0.7, 1]).range(['#16a34a', '#84cc16', '#f59e0b', '#dc2626']).clamp(true)

// titer value -> ink intensity (light slate -> near-black) for the verdict number
export function titerInk(maxTiter) {
  return d3.scaleSequential().domain([0, maxTiter || 1]).interpolator(d3.interpolateRgb('#94a3b8', '#0f172a'))
}

// 3 concentric arcs encoding "goodness" 0..1 of cost / safety / spec
export function drawMiniDonut(g, cx, cy, verdict, baseR = 7) {
  const arcs = [
    { v: verdict.cost_good, col: '#0891b2' },
    { v: verdict.risk_good, col: '#16a34a' },
    { v: verdict.spec_good, col: '#7c3aed' },
  ]
  arcs.forEach((a, k) => {
    const r0 = baseR + k * 4.4
    const arcGen = d3.arc().innerRadius(r0).outerRadius(r0 + 3.4).startAngle(0)
    g.append('path').attr('transform', `translate(${cx},${cy})`).attr('d', arcGen.endAngle(2 * Math.PI)()).attr('fill', '#eef2f7')
    g.append('path').attr('transform', `translate(${cx},${cy})`).attr('d', arcGen.endAngle(2 * Math.PI * Math.max(0.001, a.v))()).attr('fill', a.col)
  })
}

// The verdict cap glyph, reused as a row cap (TiterStrip), a leaf (FeedTree) or a panel.
// opt: { x, y, w, h, m (metrics), color, maxTiter, before (array|null), compact }
export function drawVerdictCap(g, opt) {
  const { x, y, w, h, m, color, maxTiter, before } = opt
  const ink = titerInk(maxTiter)
  const cap = g.append('g')
  cap.append('rect').attr('x', x).attr('y', y).attr('width', w).attr('height', h).attr('rx', 12)
    .attr('fill', '#ffffff').attr('stroke', m.pareto ? color : '#e2e8f0').attr('stroke-width', m.pareto ? 1.8 : 1)
  cap.append('text').attr('x', x + 12).attr('y', y + 26).attr('class', 'g-titer').attr('fill', ink(m.final_titer)).text(Math.round(m.final_titer))
  cap.append('text').attr('x', x + 12).attr('y', y + 39).attr('class', 'g-unit').text('mg/L Titer')
  cap.append('text').attr('x', x + 12).attr('y', y + 55).attr('class', 'g-fold').text(`扩增 ${m.expansion_fold}×`)
  // Pareto -> small star by the number (border already thickens too); skip if delta occupies that corner
  if (before && before.length) {
    const dt = m.final_titer - before[before.length - 1].titer
    cap.append('text').attr('x', x + w - 10).attr('y', y + 18).attr('text-anchor', 'end').attr('class', 'g-delta')
      .attr('fill', dt >= 0 ? '#16a34a' : '#dc2626').text((dt >= 0 ? '▲+' : '▼') + Math.round(dt))
  } else if (m.pareto) {
    cap.append('text').attr('x', x + w - 9).attr('y', y + 18).attr('text-anchor', 'end').attr('class', 'g-star').text('★')
  }
  drawMiniDonut(cap, x + w - 22, y + h - 28, m.verdict, 7)
  return cap
}

// Inject shared CSS classes once (scoped styles can't reach d3-created nodes across files).
let injected = false
export function ensureGlyphStyles() {
  if (injected || typeof document === 'undefined') return
  injected = true
  const css = `
  .g-titer{font:800 22px/1 inherit;}
  .g-unit{font-size:9px;fill:#94a3b8;}
  .g-fold{font-size:10px;fill:#475569;}
  .g-delta{font:700 13px/1 inherit;}
  .g-star{font:700 10px/1 inherit;fill:#d97706;}
  `
  const s = document.createElement('style'); s.textContent = css; document.head.appendChild(s)
}

// Serialize an <svg> element to a downloadable .svg file (for publication figures).
export function downloadSvg(svgEl, filename = 'figure.svg') {
  if (!svgEl) return
  const clone = svgEl.cloneNode(true)
  clone.setAttribute('xmlns', 'http://www.w3.org/2000/svg')
  // inline a white background for the figure
  const bg = document.createElementNS('http://www.w3.org/2000/svg', 'rect')
  bg.setAttribute('width', svgEl.getAttribute('width') || svgEl.clientWidth)
  bg.setAttribute('height', svgEl.getAttribute('height') || svgEl.clientHeight)
  bg.setAttribute('fill', '#ffffff')
  clone.insertBefore(bg, clone.firstChild)
  const data = new XMLSerializer().serializeToString(clone)
  const blob = new Blob([data], { type: 'image/svg+xml;charset=utf-8' })
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob); a.download = filename; a.click()
  URL.revokeObjectURL(a.href)
}
