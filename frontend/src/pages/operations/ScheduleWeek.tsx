// One week of a schedule (FR-OPS-03): weekday tabs with the Gantt chart or the table of the
// chosen day. The Schedule page shows a stored version with it, the upload drawer the blocks
// of a checked file (FR-OPS-04).
import { Table, Tabs } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo } from "react";

import type { ScheduleBlock, ScheduleBlockKind } from "../../api/types";
import { EMPTY_VALUE } from "../../format";
import { useT } from "../../i18n/useT";
import { blocksByVehicle, clockTime, type ScheduleView, WEEKDAYS, weekdayName } from "./schedule";
import { type ChartRow, ScheduleChart, ScheduleLegend } from "./ScheduleChart";

interface TableRow extends ScheduleBlock {
  vehicleName: string;
}

interface WeekProps {
  /** The week's blocks (a schedule's, or a checked file's in the upload preview). */
  blocks: ScheduleBlock[];
  /** The operator's vehicles (id and name), in name order. */
  vehicles: { id: string; name: string }[];
  view: ScheduleView;
  weekday: number;
  onWeekday: (weekday: number) => void;
}

/** The weekday tabs with the chart or the table of the chosen day. */
export function ScheduleWeek({ blocks, vehicles, view, weekday, onWeekday }: WeekProps) {
  const { t, i18n } = useT();
  const kinds = useMemo(
    () => new Set<ScheduleBlockKind>(blocks.map((block) => block.kind)),
    [blocks],
  );
  const scheduled = useMemo(() => new Set(blocks.map((block) => block.vehicle_id)), [blocks]);
  const timeText = (time: string) => {
    const clock = clockTime(time);
    return clock.nextDay ? t("operations:schedule.nextDay", { time: clock.time }) : clock.time;
  };

  const dayView = (day: number) => {
    const byVehicle = blocksByVehicle(blocks, day);
    // Every vehicle of the operator, plus any the schedule names that the list does not have;
    // vehicles the schedule never uses (no block on any day) go last.
    const known = new Set(vehicles.map((vehicle) => vehicle.id));
    const rows: ChartRow[] = [
      ...vehicles,
      ...[...byVehicle.keys()]
        .filter((id) => !known.has(id))
        .map((id) => ({ id, name: EMPTY_VALUE })),
    ]
      .map((vehicle) => ({ ...vehicle, blocks: byVehicle.get(vehicle.id) ?? [] }))
      .sort((a, b) => Number(!scheduled.has(a.id)) - Number(!scheduled.has(b.id)));
    const name = weekdayName(day, i18n.language, "long");

    if (view === "chart") {
      return (
        <>
          <ScheduleChart
            rows={rows}
            label={t("operations:schedule.chartLabel", { day: name })}
            timeText={timeText}
          />
          <ScheduleLegend kinds={kinds} />
        </>
      );
    }
    const tableRows: TableRow[] = rows.flatMap((row) =>
      row.blocks.map((block) => ({ ...block, vehicleName: row.name })),
    );
    const columns: ColumnsType<TableRow> = [
      { key: "vehicle", title: t("operations:schedule.column.vehicle"), dataIndex: "vehicleName" },
      {
        key: "start",
        title: t("operations:schedule.column.start"),
        render: (_value, block) => timeText(block.start_time),
      },
      {
        key: "end",
        title: t("operations:schedule.column.end"),
        render: (_value, block) => timeText(block.end_time),
      },
      {
        key: "kind",
        title: t("operations:schedule.column.kind"),
        render: (_value, block) => t(`operations:schedule.kind.${block.kind}`),
      },
    ];
    return (
      <Table<TableRow>
        aria-label={t("operations:schedule.chartLabel", { day: name })}
        rowKey="id"
        size="small"
        columns={columns}
        dataSource={tableRows}
        pagination={false}
        locale={{ emptyText: t("operations:schedule.noService") }}
      />
    );
  };

  return (
    <Tabs
      activeKey={String(weekday)}
      onChange={(key) => onWeekday(Number(key))}
      items={WEEKDAYS.map((day) => ({
        key: String(day),
        label: weekdayName(day, i18n.language, "short"),
        children: day === weekday ? dayView(day) : null,
      }))}
    />
  );
}
