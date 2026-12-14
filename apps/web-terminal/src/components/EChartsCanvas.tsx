import React from 'react'
import ReactEChartsCore from 'echarts-for-react/lib/core'
import type { EChartsReactProps } from 'echarts-for-react/lib/types'
import * as echarts from 'echarts/core'
import {
  BarChart,
  HeatmapChart,
  LineChart,
  RadarChart,
  ScatterChart,
  TreemapChart,
} from 'echarts/charts'
import {
  DataZoomComponent,
  GridComponent,
  LegendComponent,
  MarkAreaComponent,
  MarkLineComponent,
  MarkPointComponent,
  RadarComponent,
  TitleComponent,
  ToolboxComponent,
  TooltipComponent,
  VisualMapComponent,
} from 'echarts/components'
import { CanvasRenderer } from 'echarts/renderers'

echarts.use([
  LineChart,
  BarChart,
  RadarChart,
  HeatmapChart,
  TreemapChart,
  ScatterChart,
  TitleComponent,
  TooltipComponent,
  LegendComponent,
  GridComponent,
  RadarComponent,
  VisualMapComponent,
  DataZoomComponent,
  MarkLineComponent,
  MarkAreaComponent,
  MarkPointComponent,
  ToolboxComponent,
  CanvasRenderer,
])

function resolveDefaultExport<T>(mod: T): T {
  let current: unknown = mod
  while (current && typeof current === 'object' && 'default' in current) {
    current = (current as { default: unknown }).default
  }
  return current as T
}

const ResolvedReactEChartsCore = resolveDefaultExport(ReactEChartsCore)

export type EChartsCanvasProps = Omit<EChartsReactProps, 'echarts'>

export const EChartsCanvas: React.FC<EChartsCanvasProps> = (props) => {
  return <ResolvedReactEChartsCore echarts={echarts} {...props} />
}

export default EChartsCanvas
