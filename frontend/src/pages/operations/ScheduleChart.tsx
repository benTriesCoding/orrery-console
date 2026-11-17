// The Gantt chart of one weekday (FR-OPS-03): one row per vehicle over 05:00-25:00 (01:00 the
// next morning), its blocks coloured by kind, with the legend below. Hovering or focusing a
// block tells its kind and times; the page's table view lists the same blocks as text.
import { Flex, theme, Tooltip, Typography } from "antd";

import type { ScheduleBlock, ScheduleBlockKind } from "../../api/types";
import { useT } from "../../i18n/useT";
import { AXIS_END, AXIS_HOURS, AXIS_START, BLOCK_COLORS, BLOCK_KINDS, blockBox } from "./schedule";

export interface ChartRow {
  id: string;
  name: string;
  blocks: ScheduleBlock[];
}

interface ScheduleChartProps {
  rows: ChartRow[];
  /** Accessible name of the chart, e.g. "Schedule for Monday". */
  label: string;
  /** A service time as shown to the user, e.g. "25:30" -> "01:30 (+1 day)". */
  timeText: (time: string) => string;
}

const NAME_WIDTH = 96;
const ROW_HEIGHT = 32;
const SPAN = AXIS_END - AXIS_START;

/** Where an hour sits on the axis, in percent. */
function hourAt(hour: number): number {
  return ((hour * 60 - AXIS_START) / SPAN) * 100;
}

export function ScheduleChart({ rows, label, timeText }: ScheduleChartProps) {
  const { t } = useT();
  const { token } = theme.useToken();
  // A thin line every hour behind the blocks.
  const grid = `repeating-linear-gradient(to right, ${token.colorBorderSecondary} 0 1px, transparent 1px ${100 / (SPAN / 60)}%)`;

  return (
    <div style={{ overflowX: "auto" }}>
      <div role="figure" aria-label={label} style={{ minWidth: 720 }}>
        <Flex aria-hidden>
          <div style={{ width: NAME_WIDTH, flexShrink: 0 }} />
          <div style={{ position: "relative", flex: 1, height: 22 }}>
            {AXIS_HOURS.map((hour) => (
              <span
                key={hour}
                style={{
                  position: "absolute",
                  left: `${hourAt(hour)}%`,
                  transform: `translateX(${hour === AXIS_HOURS[0] ? 0 : hour === 25 ? -100 : -50}%)`,
                  fontSize: 11,
                  color: token.colorTextSecondary,
                }}
              >
                {String(hour % 24).padStart(2, "0")}:00
              </span>
            ))}
          </div>
        </Flex>
        {rows.map((row) => (
          <Flex
            key={row.id}
            align="center"
            style={{ height: ROW_HEIGHT, borderTop: `1px solid ${token.colorBorderSecondary}` }}
          >
            <Typography.Text style={{ width: NAME_WIDTH, flexShrink: 0 }} ellipsis>
              {row.name}
            </Typography.Text>
            <div style={{ position: "relative", flex: 1, height: "100%", backgroundImage: grid }}>
              {row.blocks.length === 0 && (
                <Typography.Text
                  type="secondary"
                  style={{ position: "absolute", left: 8, top: 7, fontSize: 12 }}
                >
                  {t("operations:schedule.noService")}
                </Typography.Text>
              )}
              {row.blocks.map((block) => {
                const box = blockBox(block.start_time, block.end_time);
                if (!box) {
                  return null;
                }
                const text = t("operations:schedule.block", {
                  kind: t(`operations:schedule.kind.${block.kind}`),
                  start: timeText(block.start_time),
                  end: timeText(block.end_time),
                });
                return (
                  <Tooltip key={block.id} title={text} trigger={["hover", "focus"]}>
                    <div
                      role="img"
                      aria-label={text}
                      tabIndex={0}
                      style={{
                        position: "absolute",
                        left: `${box.left}%`,
                        width: `${box.width}%`,
                        top: 7,
                        bottom: 7,
                        background: BLOCK_COLORS[block.kind],
                        borderRadius: 3,
                        boxShadow: "inset -1px 0 0 rgb(255 255 255 / 80%)",
                      }}
                    />
                  </Tooltip>
                );
              })}
            </div>
          </Flex>
        ))}
      </div>
    </div>
  );
}

/** The kinds that occur in the schedule, with their colours (FR-OPS-03 legend). */
export function ScheduleLegend({ kinds }: { kinds: ReadonlySet<ScheduleBlockKind> }) {
  const { t } = useT();
  return (
    <Flex
      role="group"
      aria-label={t("operations:schedule.legend")}
      wrap
      align="center"
      gap="4px 16px"
      style={{ fontSize: 12, marginTop: 12 }}
    >
      <Typography.Text strong style={{ fontSize: 12 }}>
        {t("operations:schedule.legend")}
      </Typography.Text>
      {BLOCK_KINDS.filter((kind) => kinds.has(kind)).map((kind) => (
        <Flex key={kind} align="center" gap={6}>
          <span
            aria-hidden
            style={{ width: 14, height: 10, borderRadius: 2, background: BLOCK_COLORS[kind] }}
          />
          {t(`operations:schedule.kind.${kind}`)}
        </Flex>
      ))}
    </Flex>
  );
}
