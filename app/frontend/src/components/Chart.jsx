import { useEffect, useRef } from 'react'
import * as echarts from 'echarts/core'
import { LineChart, BarChart, PieChart, GaugeChart, ScatterChart, GraphChart } from 'echarts/charts'
import {
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  MarkAreaComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  LineChart,
  BarChart,
  PieChart,
  GaugeChart,
  ScatterChart,
  GraphChart,
  GridComponent,
  TooltipComponent,
  LegendComponent,
  MarkLineComponent,
  MarkAreaComponent,
  CanvasRenderer,
])

export default function Chart({ option, height = 260, label = 'Diagramm', onClick }) {
  const ref = useRef(null)
  const chartRef = useRef(null)
  const clickRef = useRef(onClick)
  clickRef.current = onClick

  useEffect(() => {
    const el = ref.current
    if (!el) return undefined
    const chart = echarts.init(el, null, { renderer: 'canvas' })
    chartRef.current = chart
    if (onClick) {
      chart.on('click', (params) => {
        if (clickRef.current) clickRef.current(params)
      })
    }
    const ro = new ResizeObserver(() => {
      try {
        chart.resize()
      } catch {
        /* ignoriert */
      }
    })
    ro.observe(el)
    return () => {
      ro.disconnect()
      chart.dispose()
      chartRef.current = null
    }
    // onClick wird über clickRef aktuell gehalten
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  useEffect(() => {
    if (chartRef.current && option) {
      chartRef.current.setOption(option, true)
    }
  }, [option])

  return <div ref={ref} className="chart" style={{ height }} role="img" aria-label={label} />
}
