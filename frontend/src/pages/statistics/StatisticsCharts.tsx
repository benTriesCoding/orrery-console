// The Statistics charts (FR-STAT-04, D-140), drawn with Recharts (D-141): calls by outcome
// (donut), pooling ratio (donut with the share in the middle), calls by hour of day (columns)
// and the daily trend (two lines on one axis). They show the period and operator chosen in the
// page's filter bar, like the KPI cards above them. Every chart has a legend or a caption that
// names what it shows, a tooltip on hover or keyboard focus, and a table view.
import { Col, Empty, Flex, Row, theme, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import type { ReactElement } from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Line,
  LineChart,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  type TooltipContentProps,
  XAxis,
  YAxis,
} from "recharts";

import type { StatsCharts } from "../../api/types";
import { type FormatContext, formatNumber, formatPercent } from "../../format";
import { useT } from "../../i18n/useT";
import { ChartCard, ChartLegend, ChartTooltipBox } from "./ChartCard";
import {
  ALL_CALLS_COLOR,
  AXIS_COLOR,
  busiestHour,
  type DayRow,
  dayRows,
  GRID_COLOR,
  type HourRow,
  hourRows,
  OUTCOME_COLORS,
  type OutcomeRow,
  outcomeRows,
  POOLED_COLOR,
  pooledShare,
  SOLO_COLOR,
  totalCalls,
} from "./chartData";

const HEIGHT = 240;
/** Between donut segments: a 2px gap in the card's colour, never a border (D-140). */
const GAP = { stroke: "#ffffff", strokeWidth: 2 };
const AXIS_TICK = { fontSize: 12 };

function Frame({ children }: { children: ReactElement }) {
  return (
    <ResponsiveContainer width="100%" height={HEIGHT}>
      {children}
    </ResponsiveContainer>
  );
}

function OutcomeChart({ charts, ctx }: { charts: StatsCharts; ctx: FormatContext }) {
  const { t } = useT();
  const rows = outcomeRows(charts);
  const name = (row: OutcomeRow) => t(`statistics:charts.outcome.${row.outcome}`);
  const amount = (row: OutcomeRow) =>
    `${formatNumber(row.calls, ctx)} (${formatPercent(row.share, ctx)})`;
  const columns: ColumnsType<OutcomeRow> = [
    {
      key: "outcome",
      title: t("statistics:charts.column.outcome"),
      render: (_v, row) => name(row),
    },
    {
      key: "calls",
      title: t("statistics:charts.column.calls"),
      align: "right",
      render: (_v, row) => formatNumber(row.calls, ctx),
    },
    {
      key: "share",
      title: t("statistics:charts.column.share"),
      align: "right",
      render: (_v, row) => formatPercent(row.share, ctx),
    },
  ];

  return (
    <ChartCard
      title={t("statistics:charts.outcomes.title")}
      caption={t("statistics:charts.outcomes.caption", { count: totalCalls(charts) })}
      rows={rows}
      columns={columns}
      rowKey="outcome"
      chart={
        <Flex vertical gap={8}>
          <Frame>
            <PieChart>
              <Pie
                data={rows.filter((row) => row.calls > 0)}
                dataKey="calls"
                nameKey="outcome"
                innerRadius="58%"
                outerRadius="88%"
                startAngle={90}
                endAngle={-270}
                isAnimationActive={false}
                {...GAP}
              >
                {rows
                  .filter((row) => row.calls > 0)
                  .map((row) => (
                    <Cell key={row.outcome} fill={OUTCOME_COLORS[row.outcome]} />
                  ))}
              </Pie>
              <Tooltip
                content={(props: TooltipContentProps) => {
                  const row = props.payload?.[0]?.payload as OutcomeRow | undefined;
                  return props.active && row ? (
                    <ChartTooltipBox
                      lines={[
                        {
                          key: row.outcome,
                          color: OUTCOME_COLORS[row.outcome],
                          label: name(row),
                          value: amount(row),
                        },
                      ]}
                    />
                  ) : null;
                }}
              />
            </PieChart>
          </Frame>
          <ChartLegend
            items={rows.map((row) => ({
              key: row.outcome,
              color: OUTCOME_COLORS[row.outcome],
              label: name(row),
              value: amount(row),
            }))}
          />
        </Flex>
      }
    />
  );
}

interface PoolingRow {
  key: "pooled" | "solo";
  calls: number;
}

function PoolingChart({ charts, ctx }: { charts: StatsCharts; ctx: FormatContext }) {
  const { t } = useT();
  const { token } = theme.useToken();
  const share = pooledShare(charts);
  const rows: PoolingRow[] = [
    { key: "pooled", calls: charts.pooled },
    { key: "solo", calls: charts.solo },
  ];
  const colors = { pooled: POOLED_COLOR, solo: SOLO_COLOR };
  const name = (row: PoolingRow) => t(`statistics:charts.pooling.${row.key}`);
  const completed = charts.pooled + charts.solo;
  const columns: ColumnsType<PoolingRow> = [
    { key: "kind", title: t("statistics:charts.column.calls"), render: (_v, row) => name(row) },
    {
      key: "calls",
      title: t("statistics:charts.column.completed"),
      align: "right",
      render: (_v, row) => formatNumber(row.calls, ctx),
    },
    {
      key: "share",
      title: t("statistics:charts.column.share"),
      align: "right",
      render: (_v, row) => formatPercent(completed > 0 ? row.calls / completed : null, ctx),
    },
  ];

  return (
    <ChartCard
      title={t("statistics:charts.pooling.title")}
      caption={t("statistics:charts.pooling.caption", { count: completed })}
      rows={rows}
      columns={columns}
      rowKey="key"
      chart={
        <Flex vertical gap={8}>
          <div style={{ position: "relative" }}>
            <Frame>
              <PieChart>
                <Pie
                  data={rows}
                  dataKey="calls"
                  nameKey="key"
                  innerRadius="66%"
                  outerRadius="88%"
                  startAngle={90}
                  endAngle={-270}
                  isAnimationActive={false}
                  {...GAP}
                >
                  {rows.map((row) => (
                    <Cell key={row.key} fill={colors[row.key]} />
                  ))}
                </Pie>
                <Tooltip
                  content={(props: TooltipContentProps) => {
                    const row = props.payload?.[0]?.payload as PoolingRow | undefined;
                    return props.active && row ? (
                      <ChartTooltipBox
                        lines={[
                          {
                            key: row.key,
                            color: colors[row.key],
                            label: name(row),
                            value: formatNumber(row.calls, ctx),
                          },
                        ]}
                      />
                    ) : null;
                  }}
                />
              </PieChart>
            </Frame>
            {/* The ratio itself, in the middle of the ring (text colours, not the ring's). */}
            <Flex
              vertical
              align="center"
              justify="center"
              style={{ position: "absolute", inset: 0, pointerEvents: "none" }}
            >
              <Typography.Text strong style={{ fontSize: 28, lineHeight: 1.2 }}>
                {formatPercent(share, ctx)}
              </Typography.Text>
              <Typography.Text style={{ color: token.colorTextSecondary }}>
                {t("statistics:charts.pooling.centre")}
              </Typography.Text>
            </Flex>
          </div>
          <ChartLegend
            items={rows.map((row) => ({
              key: row.key,
              color: colors[row.key],
              label: name(row),
              value: formatNumber(row.calls, ctx),
            }))}
          />
        </Flex>
      }
    />
  );
}

function HourChart({ charts, ctx }: { charts: StatsCharts; ctx: FormatContext }) {
  const { t } = useT();
  const { token } = theme.useToken();
  const rows = hourRows(charts);
  const busiest = busiestHour(rows);
  const span = (row: HourRow) => `${row.label}:00–${String(row.hour + 1).padStart(2, "0")}:00`;
  const columns: ColumnsType<HourRow> = [
    { key: "hour", title: t("statistics:charts.column.hour"), render: (_v, row) => span(row) },
    {
      key: "calls",
      title: t("statistics:charts.column.calls"),
      align: "right",
      render: (_v, row) => formatNumber(row.calls, ctx),
    },
  ];

  return (
    <ChartCard
      title={t("statistics:charts.hours.title")}
      caption={
        busiest
          ? t("statistics:charts.hours.busiest", { hours: span(busiest), count: busiest.calls })
          : undefined
      }
      rows={rows}
      columns={columns}
      rowKey="hour"
      chart={
        <Frame>
          <BarChart data={rows} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid vertical={false} stroke={GRID_COLOR} />
            <XAxis
              dataKey="label"
              tick={{ ...AXIS_TICK, fill: token.colorTextTertiary }}
              tickLine={false}
              axisLine={{ stroke: AXIS_COLOR }}
              interval={2}
            />
            <YAxis
              allowDecimals={false}
              width={40}
              tick={{ ...AXIS_TICK, fill: token.colorTextTertiary }}
              tickLine={false}
              axisLine={false}
            />
            <Tooltip
              cursor={{ fill: token.colorFillTertiary }}
              content={(props: TooltipContentProps) => {
                const row = props.payload?.[0]?.payload as HourRow | undefined;
                return props.active && row ? (
                  <ChartTooltipBox
                    heading={span(row)}
                    lines={[
                      {
                        key: "calls",
                        color: ALL_CALLS_COLOR,
                        label: t("statistics:charts.series.calls"),
                        value: formatNumber(row.calls, ctx),
                      },
                    ]}
                  />
                ) : null;
              }}
            />
            <Bar
              dataKey="calls"
              fill={ALL_CALLS_COLOR}
              radius={[4, 4, 0, 0]}
              maxBarSize={24}
              isAnimationActive={false}
            />
          </BarChart>
        </Frame>
      }
    />
  );
}

function DailyChart({ charts, ctx }: { charts: StatsCharts; ctx: FormatContext }) {
  const { t } = useT();
  const { token } = theme.useToken();
  const rows = dayRows(charts, ctx);
  const series = [
    { key: "calls" as const, color: ALL_CALLS_COLOR, label: t("statistics:charts.series.calls") },
    {
      key: "completed" as const,
      color: OUTCOME_COLORS.completed,
      label: t("statistics:charts.series.completed"),
    },
  ];
  // Markers help with a few days; on a long period they would crowd the lines.
  const dot = rows.length <= 31 ? { r: 4, strokeWidth: 2, stroke: "#ffffff" } : false;
  const columns: ColumnsType<DayRow> = [
    { key: "day", title: t("statistics:charts.column.day"), render: (_v, row) => row.label },
    ...series.map((item) => ({
      key: item.key,
      title: item.label,
      align: "right" as const,
      render: (_v: unknown, row: DayRow) => formatNumber(row[item.key], ctx),
    })),
  ];

  return (
    <ChartCard
      title={t("statistics:charts.daily.title")}
      rows={rows}
      columns={columns}
      rowKey="day"
      chart={
        <Flex vertical gap={8}>
          <Frame>
            <LineChart data={rows} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
              <CartesianGrid vertical={false} stroke={GRID_COLOR} />
              <XAxis
                dataKey="label"
                tick={{ ...AXIS_TICK, fill: token.colorTextTertiary }}
                tickLine={false}
                axisLine={{ stroke: AXIS_COLOR }}
                minTickGap={16}
              />
              <YAxis
                allowDecimals={false}
                width={40}
                tick={{ ...AXIS_TICK, fill: token.colorTextTertiary }}
                tickLine={false}
                axisLine={false}
              />
              <Tooltip
                cursor={{ stroke: AXIS_COLOR, strokeWidth: 1 }}
                content={(props: TooltipContentProps) => {
                  const row = props.payload?.[0]?.payload as DayRow | undefined;
                  return props.active && row ? (
                    <ChartTooltipBox
                      heading={row.label}
                      lines={series.map((item) => ({
                        key: item.key,
                        color: item.color,
                        label: item.label,
                        value: formatNumber(row[item.key], ctx),
                      }))}
                    />
                  ) : null;
                }}
              />
              {series.map((item) => (
                <Line
                  key={item.key}
                  type="linear"
                  dataKey={item.key}
                  name={item.label}
                  stroke={item.color}
                  strokeWidth={2}
                  dot={dot ? { ...dot, fill: item.color } : false}
                  activeDot={{ r: 5, strokeWidth: 2, stroke: "#ffffff" }}
                  isAnimationActive={false}
                />
              ))}
            </LineChart>
          </Frame>
          <ChartLegend
            items={series.map((item) => ({
              key: item.key,
              color: item.color,
              label: item.label,
              shape: "line" as const,
            }))}
          />
        </Flex>
      }
    />
  );
}

/** The four charts, two per row on a wide screen; one message when the period has no calls. */
export function StatisticsCharts({ charts, ctx }: { charts: StatsCharts; ctx: FormatContext }) {
  const { t } = useT();
  return (
    <section aria-label={t("statistics:charts.title")}>
      <Typography.Title level={5}>{t("statistics:charts.title")}</Typography.Title>
      {totalCalls(charts) === 0 ? (
        <Empty image={Empty.PRESENTED_IMAGE_SIMPLE} description={t("statistics:charts.noCalls")} />
      ) : (
        <Row gutter={[16, 16]}>
          <Col xs={24} xl={12}>
            <OutcomeChart charts={charts} ctx={ctx} />
          </Col>
          <Col xs={24} xl={12}>
            <PoolingChart charts={charts} ctx={ctx} />
          </Col>
          <Col xs={24} xl={12}>
            <HourChart charts={charts} ctx={ctx} />
          </Col>
          <Col xs={24} xl={12}>
            <DailyChart charts={charts} ctx={ctx} />
          </Col>
        </Row>
      )}
    </section>
  );
}
