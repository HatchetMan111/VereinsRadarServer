export const PALETTE = ['#38bdf8', '#818cf8', '#34d399', '#f59e0b', '#fb7185', '#a78bfa', '#2dd4bf', '#f472b6', '#60a5fa', '#fbbf24']

const axisColor = (dark) => (dark ? '#94a3b8' : '#64748b')
const gridColor = (dark) => (dark ? 'rgba(148,163,184,0.14)' : 'rgba(100,116,139,0.18)')

function tooltip(dark) {
  return {
    trigger: 'axis',
    backgroundColor: dark ? '#0f172a' : '#ffffff',
    borderColor: dark ? 'rgba(148,163,184,0.25)' : '#e2e8f0',
    textStyle: { color: dark ? '#e2e8f0' : '#0f172a', fontSize: 12 },
    axisPointer: { type: 'line', lineStyle: { color: dark ? '#475569' : '#cbd5e1' } },
    confine: true,
  }
}

function legend(dark) {
  return {
    top: 0,
    left: 0,
    icon: 'roundRect',
    itemWidth: 10,
    itemHeight: 10,
    itemGap: 14,
    textStyle: { color: axisColor(dark), fontSize: 11 },
    type: 'scroll',
  }
}

export function trendOption(series, dark) {
  const dates = series.map((d) => {
    const [, m, day] = d.date.split('-')
    return `${day}.${m}.`
  })
  const live = series.map((d) => d.live_searches)
  const cached = series.map((d) => Math.max(0, d.searches - d.live_searches))
  return {
    animationDuration: 500,
    grid: { left: 6, right: 10, top: 42, bottom: 4, containLabel: true },
    legend: legend(dark),
    tooltip: { ...tooltip(dark), formatter: (params) => {
      const idx = params[0]?.dataIndex ?? 0
      const item = params[idx]?.dataIndex !== undefined ? series[params[idx].dataIndex] : series[params[0]?.dataIndex]
      const date = item ? new Date(`${item.date}T00:00:00`).toLocaleDateString('de-DE', { day: '2-digit', month: '2-digit', year: 'numeric' }) : ''
      const rows = params.map((p) => `<div style="display:flex;justify-content:space-between;gap:14px"><span>${p.marker}${p.seriesName}</span><b>${p.value}</b></div>`).join('')
      return `<div style="min-width:150px"><div style="margin-bottom:4px;opacity:.8">${date}</div>${rows}</div>`
    } },
    xAxis: {
      type: 'category',
      data: dates,
      axisLine: { lineStyle: { color: gridColor(dark) } },
      axisTick: { show: false },
      axisLabel: { color: axisColor(dark), fontSize: 10, interval: Math.max(0, Math.ceil(dates.length / 8) - 1) },
    },
    yAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: { lineStyle: { color: gridColor(dark) } },
      axisLabel: { color: axisColor(dark), fontSize: 10 },
    },
    series: [
      { name: 'Live-Suchen', type: 'bar', stack: 'suchen', data: live, itemStyle: { color: '#38bdf8', borderRadius: [0, 0, 4, 4] }, barMaxWidth: 18 },
      { name: 'Cache-Treffer', type: 'bar', stack: 'suchen', data: cached, itemStyle: { color: '#818cf8', borderRadius: [4, 4, 0, 0] }, barMaxWidth: 18 },
      { name: 'Neue Vereine', type: 'line', data: series.map((d) => d.vereine_new), smooth: true, symbol: 'circle', symbolSize: 5, lineStyle: { width: 2, color: '#34d399' }, itemStyle: { color: '#34d399' } },
      { name: 'Änderungen', type: 'line', data: series.map((d) => d.changes), smooth: true, symbol: 'circle', symbolSize: 5, lineStyle: { width: 2, color: '#f59e0b' }, itemStyle: { color: '#f59e0b' } },
    ],
  }
}

export function hbarOption(items, dark, color = '#38bdf8', maxLabel = 24) {
  const data = [...(items || [])].slice().reverse()
  return {
    animationDuration: 450,
    grid: { left: 6, right: 28, top: 6, bottom: 4, containLabel: true },
    tooltip: {
      ...tooltip(dark),
      trigger: 'item',
      formatter: (p) => `${p.name}<br/><b>${p.value}</b> Unternehmen`,
    },
    xAxis: {
      type: 'value',
      minInterval: 1,
      splitLine: { lineStyle: { color: gridColor(dark) } },
      axisLabel: { color: axisColor(dark), fontSize: 10 },
    },
    yAxis: {
      type: 'category',
      data: data.map((d) => {
        const s = String(d.label)
        return s.length > maxLabel ? `${s.slice(0, maxLabel - 1)}…` : s
      }),
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: axisColor(dark), fontSize: 11 },
    },
    series: [
      {
        type: 'bar',
        data: data.map((d) => d.value),
        barMaxWidth: 20,
        itemStyle: {
          color: typeof color === 'function' ? color : color,
          borderRadius: [0, 6, 6, 0],
        },
        label: { show: true, position: 'right', color: axisColor(dark), fontSize: 11 },
      },
    ],
  }
}

export function donutOption(items, dark) {
  const list = [...(items || [])]
  const top = list.slice(0, 6)
  const rest = list.slice(6).reduce((sum, i) => sum + i.value, 0)
  const data = rest > 0 ? [...top, { label: 'Weitere', value: rest }] : top
  return {
    animationDuration: 450,
    color: PALETTE,
    tooltip: {
      ...tooltip(dark),
      trigger: 'item',
      formatter: (p) => `${p.marker}${p.name}<br/><b>${p.value}</b> (${p.percent}%)`,
    },
    legend: {
      bottom: 0,
      left: 'center',
      icon: 'circle',
      itemWidth: 9,
      itemHeight: 9,
      itemGap: 12,
      type: 'scroll',
      textStyle: { color: axisColor(dark), fontSize: 11 },
    },
    series: [
      {
        type: 'pie',
        radius: ['46%', '70%'],
        center: ['50%', '43%'],
        avoidLabelOverlap: true,
        padAngle: 2,
        itemStyle: { borderRadius: 5, borderColor: dark ? '#0f1a2e' : '#ffffff', borderWidth: 2 },
        label: { show: false },
        emphasis: { scale: true, scaleSize: 5 },
        data: data.map((d) => ({ name: d.label, value: d.value })),
      },
    ],
  }
}

export function gaugeOption(quota, dark) {
  const limit = quota?.limit || 20
  const used = quota?.used || 0
  const remaining = Math.max(0, limit - used)
  const color = remaining === 0 ? '#fb7185' : remaining <= limit * 0.25 ? '#f59e0b' : '#38bdf8'
  return {
    series: [
      {
        type: 'gauge',
        startAngle: 210,
        endAngle: -30,
        min: 0,
        max: limit,
        progress: { show: true, width: 12, roundCap: true, itemStyle: { color } },
        axisLine: { roundCap: true, lineStyle: { width: 12, color: [[1, dark ? 'rgba(148,163,184,0.16)' : '#e2e8f0']] } },
        axisTick: { show: false },
        splitLine: { show: false },
        axisLabel: { show: false },
        pointer: { show: false },
        anchor: { show: false },
        title: { show: false },
        detail: {
          valueAnimation: true,
          offsetCenter: [0, '-6%'],
          formatter: `{a|${used}}{b| / ${limit}}`,
          rich: {
            a: { fontSize: 30, fontWeight: 700, color: dark ? '#f8fafc' : '#0f172a' },
            b: { fontSize: 15, color: axisColor(dark) },
          },
        },
        data: [{ value: used }],
      },
    ],
  }
}

const QUADRANT_COLORS = {
  favorites: '#34d399',
  profit_pearls: '#38bdf8',
  substance: '#a78bfa',
  critical: '#fb7185',
}

const QUADRANT_AREA_COLORS = {
  favorites: 'rgba(52,211,153,0.075)',
  profit_pearls: 'rgba(56,189,248,0.075)',
  substance: 'rgba(167,139,250,0.075)',
  critical: 'rgba(251,113,133,0.075)',
}

function quadrantKeyOf(x, y, thresholds) {
  const ex = thresholds?.equity ?? 30
  const my = thresholds?.margin ?? 5
  if (x >= ex && y >= my) return 'favorites'
  if (x < ex && y >= my) return 'profit_pearls'
  if (x >= ex && y < my) return 'substance'
  return 'critical'
}

export function quadrantOption(points, thresholds = { equity: 30, margin: 5 }, dark = true) {
  const thX = thresholds?.equity ?? 30
  const thY = thresholds?.margin ?? 5
  const list = (points || []).filter((p) => p && p.x !== null && p.x !== undefined && p.y !== null && p.y !== undefined)
  const xs = [thX, 0, ...list.map((p) => Number(p.x))]
  const ys = [thY, 0, ...list.map((p) => Number(p.y))]
  const minRawX = Math.min(...xs)
  const maxRawX = Math.max(...xs)
  const minRawY = Math.min(...ys)
  const maxRawY = Math.max(...ys)
  const padX = Math.max(8, (maxRawX - minRawX) * 0.12)
  const padY = Math.max(4, (maxRawY - minRawY) * 0.15)
  const minX = Math.floor(minRawX - padX)
  const maxX = Math.ceil(maxRawX + padX)
  const minY = Math.floor(minRawY - padY)
  const maxY = Math.ceil(maxRawY + padY)

  const area = (x0, y0, x1, y1, color) => [
    { xAxis: x0, yAxis: y0, itemStyle: { color } },
    { xAxis: x1, yAxis: y1 },
  ]

  const seriesData = list.map((p) => {
    const key = p.quadrant || quadrantKeyOf(Number(p.x), Number(p.y), thresholds)
    return {
      name: p.name || 'Unternehmen',
      value: [Number(p.x), Number(p.y)],
      year: p.year,
      companyId: p.companyId,
      label: p.label || p.name,
      symbolSize: p.highlight ? 18 : 12,
      itemStyle: {
        color: QUADRANT_COLORS[key] || '#38bdf8',
        borderColor: dark ? '#0b1324' : '#ffffff',
        borderWidth: p.highlight ? 3 : 1.5,
        shadowBlur: p.highlight ? 12 : 0,
        shadowColor: QUADRANT_COLORS[key] || '#38bdf8',
      },
    }
  })

  return {
    animationDuration: 450,
    grid: { left: 10, right: 24, top: 42, bottom: 10, containLabel: true },
    tooltip: {
      ...tooltip(dark),
      trigger: 'item',
      formatter: (p) => {
        if (!p.data || !p.data.value) return ''
        const [x, y] = p.data.value
        const q = quadrantKeyOf(x, y, thresholds)
        const labels = { favorites: 'Solide Favoriten', profit_pearls: 'Ertragsperlen', substance: 'Substanzstark', critical: 'Kritisch prüfen' }
        return `<div style="min-width:170px"><b>${p.name}</b>${p.data.year ? `<div style="opacity:.75">Jahr ${p.data.year}</div>` : ''}<div style="margin-top:4px">Eigenkapitalquote: <b>${x.toFixed(1)} %</b></div><div>Marge: <b>${y.toFixed(1)} %</b></div><div style="margin-top:4px;color:${QUADRANT_COLORS[q]}">${labels[q]}</div></div>`
      },
    },
    xAxis: {
      type: 'value',
      min: minX,
      max: maxX,
      name: 'Eigenkapitalquote (%)',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: axisColor(dark), fontSize: 11 },
      splitLine: { lineStyle: { color: gridColor(dark) } },
      axisLabel: { color: axisColor(dark), fontSize: 10, formatter: (v) => `${v}%` },
    },
    yAxis: {
      type: 'value',
      min: minY,
      max: maxY,
      name: 'Marge (%)',
      nameTextStyle: { color: axisColor(dark), fontSize: 11 },
      splitLine: { lineStyle: { color: gridColor(dark) } },
      axisLabel: { color: axisColor(dark), fontSize: 10, formatter: (v) => `${v}%` },
    },
    series: [
      {
        type: 'scatter',
        data: seriesData,
        label: {
          show: true,
          position: 'top',
          color: axisColor(dark),
          fontSize: 10,
          formatter: (p) => (p.data && p.data.label ? String(p.data.label).slice(0, 24) : ''),
        },
        emphasis: { scale: 1.2, label: { show: true, fontWeight: 'bold' } },
        markArea: {
          silent: true,
          label: { show: false },
          data: [
            area(thX, thY, maxX, maxY, QUADRANT_AREA_COLORS.favorites),
            area(minX, thY, thX, maxY, QUADRANT_AREA_COLORS.profit_pearls),
            area(thX, minY, maxX, thY, QUADRANT_AREA_COLORS.substance),
            area(minX, minY, thX, thY, QUADRANT_AREA_COLORS.critical),
          ],
        },
        markLine: {
          silent: true,
          symbol: 'none',
          animation: false,
          lineStyle: { color: dark ? 'rgba(148,163,184,0.55)' : 'rgba(71,85,105,0.5)', type: 'dashed', width: 1 },
          label: { show: false },
          data: [{ xAxis: thX }, { yAxis: thY }],
        },
      },
    ],
  }
}

export function networkOption(graph, dark = true) {
  const nodes = (graph?.nodes || []).map((n) => ({
    id: n.id,
    name: n.label || n.name || n.id,
    symbolSize: n.symbolSize || (n.kind === 'company' ? 48 : 34),
    category: n.category ?? (n.kind === 'company' ? 0 : n.kind === 'person' ? 1 : 2),
    kind: n.kind,
    companyId: n.company_id,
    itemStyle: {
      color: n.kind === 'company' ? '#38bdf8' : n.kind === 'person' ? '#a78bfa' : '#f59e0b',
      borderColor: dark ? '#0b1324' : '#ffffff',
      borderWidth: 2,
      shadowBlur: n.id === `c:${graph?.focus_company_id}` ? 14 : 0,
      shadowColor: '#38bdf8',
    },
    label: {
      show: true,
      position: 'bottom',
      color: axisColor(dark),
      fontSize: 10,
      formatter: (p) => {
        const name = String(p.name || '')
        return name.length > 24 ? `${name.slice(0, 23)}…` : name
      },
    },
  }))
  const links = (graph?.edges || []).map((e) => ({
    source: e.source,
    target: e.target,
    value: e.label || '',
    kind: e.kind,
    lineStyle: {
      color: e.kind === 'person' ? 'rgba(167,139,250,0.55)' : dark ? 'rgba(148,163,184,0.42)' : 'rgba(71,85,105,0.35)',
      width: e.kind === 'relation' ? 1.8 : 1.2,
      curveness: 0.08,
    },
    label: {
      show: false,
      formatter: e.label || '',
      color: axisColor(dark),
      fontSize: 9,
    },
  }))
  return {
    animationDuration: 500,
    tooltip: {
      ...tooltip(dark),
      trigger: 'item',
      formatter: (p) => {
        if (p.dataType === 'edge') return `${p.data?.value || 'Verbindung'}`
        const kind = p.data?.kind === 'company' ? 'Unternehmen' : p.data?.kind === 'person' ? 'Schlüsselperson' : 'Externe Organisation'
        return `<b>${p.name}</b><br/><span style="opacity:.75">${kind}</span>`
      },
    },
    series: [
      {
        type: 'graph',
        layout: 'force',
        roam: true,
        draggable: true,
        focusNodeAdjacency: true,
        categories: graph?.categories || [{ name: 'Unternehmen' }, { name: 'Personen' }, { name: 'Externe' }],
        data: nodes,
        links,
        force: { repulsion: 360, edgeLength: [70, 170], gravity: 0.1 },
        edgeSymbol: ['none', 'none'],
        edgeLabel: { show: false },
        lineStyle: { opacity: 0.85, curveness: 0.08 },
        emphasis: { focus: 'adjacency', lineStyle: { width: 2.5 }, label: { show: true } },
        labelLayout: { hideOverlap: true },
      },
    ],
  }
}
