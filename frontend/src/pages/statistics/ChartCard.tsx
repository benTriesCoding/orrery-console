// One chart on the Statistics page (FR-STAT-04): a card with the chart's title, a short caption
// (the chart's headline, e.g. the busiest hour) and a Chart / Table switch. The table shows the
// same values as text, for screen readers, printing and the lighter colours (D-140).
//
// Also the pieces the charts share: a legend in text tokens with a coloured key beside each
// name (text never takes a series colour), and the tooltip box (value first, name after).
import { Card, Flex, Segmented, Table, theme, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { type ReactNode, useState } from "react";

import { useT } from "../../i18n/useT";

type View = "chart" | "table";

interface ChartCardProps<Row> {
  title: string;
  caption?: string;
  /** The chart; shown in the Chart view. */
  chart: ReactNode;
  /** The same values as a table (the Table view). */
  rows: Row[];
  columns: ColumnsType<Row>;
  rowKey: keyof Row & string;
}

export function ChartCard<Row extends object>({
  title,
  caption,
  chart,
  rows,
  columns,
  rowKey,
}: ChartCardProps<Row>) {
  const { t } = useT();
  const [view, setView] = useState<View>("chart");

  return (
    <Card
      size="small"
      title={title}
      style={{ height: "100%" }}
      extra={
        <Segmented<View>
          size="small"
          aria-label={t("statistics:charts.view.label", { title })}
          value={view}
          options={[
            { value: "chart", label: t("statistics:charts.view.chart") },
            { value: "table", label: t("statistics:charts.view.table") },
          ]}
          onChange={setView}
        />
      }
    >
      <Flex vertical gap={8}>
        {caption && <Typography.Text type="secondary">{caption}</Typography.Text>}
        {view === "chart" ? (
          chart
        ) : (
          <Table<Row>
            aria-label={title}
            size="small"
            rowKey={rowKey}
            columns={columns}
            dataSource={rows}
            pagination={false}
            scroll={{ y: 260 }}
          />
        )}
      </Flex>
    </Card>
  );
}

export interface LegendItem {
  key: string;
  color: string;
  label: string;
  /** Shown after the label, e.g. "412 (39.1%)". */
  value?: string;
  /** "line" for line charts; filled square otherwise. */
  shape?: "square" | "line";
}

/** A legend: the coloured key beside each name; names and values in text colours. */
export function ChartLegend({ items }: { items: LegendItem[] }) {
  const { token } = theme.useToken();
  return (
    <Flex wrap gap="4px 16px" justify="center" role="list">
      {items.map((item) => (
        <Flex key={item.key} align="center" gap={6} role="listitem">
          <span
            aria-hidden
            style={{
              display: "inline-block",
              width: item.shape === "line" ? 14 : 10,
              height: item.shape === "line" ? 2 : 10,
              borderRadius: item.shape === "line" ? 1 : 2,
              background: item.color,
            }}
          />
          <Typography.Text style={{ color: token.colorTextSecondary }}>
            {item.label}
          </Typography.Text>
          {item.value && <Typography.Text strong>{item.value}</Typography.Text>}
        </Flex>
      ))}
    </Flex>
  );
}

export interface TooltipLine {
  key: string;
  color: string;
  label: string;
  value: string;
}

/** The hover box: an optional heading (e.g. the day), then the value first, the name after. */
export function ChartTooltipBox({ heading, lines }: { heading?: string; lines: TooltipLine[] }) {
  const { token } = theme.useToken();
  return (
    <div
      style={{
        background: token.colorBgElevated,
        boxShadow: token.boxShadowSecondary,
        borderRadius: token.borderRadius,
        padding: "8px 12px",
        minWidth: 120,
      }}
    >
      {heading && (
        <Typography.Text type="secondary" style={{ display: "block", marginBottom: 4 }}>
          {heading}
        </Typography.Text>
      )}
      {lines.map((line) => (
        <Flex key={line.key} align="center" gap={8}>
          <span
            aria-hidden
            style={{ width: 12, height: 2, borderRadius: 1, background: line.color }}
          />
          <Typography.Text strong>{line.value}</Typography.Text>
          <Typography.Text type="secondary">{line.label}</Typography.Text>
        </Flex>
      ))}
    </div>
  );
}
