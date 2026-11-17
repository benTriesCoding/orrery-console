// The event log (FR-DASH-07), under the Real-time panel: the region's latest 200 events,
// newest first, each with its time in the region's timezone and a sentence in the user's
// language. Clicking an event (or Enter on it) highlights its vehicle and stop on the map
// (FR-DASH-08). The list scrolls inside the panel.
import { Collapse, Flex, Typography } from "antd";
import { memo, useMemo } from "react";

import type { LiveEvent, LiveStatus } from "../../api/types";
import { formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { useLive } from "../../live/liveContext";
import { useFormatContext } from "../../region/regionContext";
import { eventMessageKey, eventValues } from "./eventMessage";

const LIST_HEIGHT = 320;

interface EventRowProps {
  event: LiveEvent;
  time: string;
  message: string;
  selected: boolean;
  onSelect?: (event: LiveEvent) => void;
}

const EventRow = memo(function EventRow({
  event,
  time,
  message,
  selected,
  onSelect,
}: EventRowProps) {
  const select = onSelect ? () => onSelect(event) : undefined;
  return (
    <div
      role="listitem"
      className={`orrery-event${selected ? " orrery-event--selected" : ""}`}
      style={{
        display: "flex",
        gap: 8,
        padding: "4px 6px",
        borderRadius: 4,
        cursor: select ? "pointer" : "default",
        background: selected ? "rgb(15 118 110 / 12%)" : undefined,
      }}
      tabIndex={select ? 0 : undefined}
      aria-current={selected || undefined}
      onClick={select}
      onKeyDown={(keyEvent) => {
        if (select && (keyEvent.key === "Enter" || keyEvent.key === " ")) {
          keyEvent.preventDefault();
          select();
        }
      }}
    >
      <Typography.Text
        type="secondary"
        style={{ fontSize: 12, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}
      >
        {time}
      </Typography.Text>
      <Typography.Text style={{ fontSize: 12 }}>{message}</Typography.Text>
    </div>
  );
});

interface EventLogPanelProps {
  selectedEventId: string | null;
  onSelect: (event: LiveEvent) => void;
}

export function EventLogPanel({ selectedEventId, onSelect }: EventLogPanelProps) {
  const { t } = useT();
  const ctx = useFormatContext();
  const { data } = useLive();
  const events = data?.events;

  const rows = useMemo(() => {
    if (!events || !ctx) {
      return [];
    }
    const statusLabel = (status: LiveStatus) => t(`dashboard:status.${status}`);
    return events.map((event) => ({
      event,
      time: formatDateTime(event.ts, ctx, { style: "timeSeconds" }),
      message: t(eventMessageKey(event.type), eventValues(event, ctx, statusLabel)),
      linked: Boolean(event.vehicle_id ?? event.stop_id),
    }));
  }, [events, ctx, t]);

  const list =
    rows.length === 0 ? (
      <Typography.Text type="secondary">{t("dashboard:events.empty")}</Typography.Text>
    ) : (
      <Flex
        vertical
        gap={2}
        role="list"
        aria-label={t("dashboard:events.title")}
        style={{ maxHeight: LIST_HEIGHT, overflowY: "auto" }}
      >
        {rows.map((row) => (
          <EventRow
            key={row.event.id}
            event={row.event}
            time={row.time}
            message={row.message}
            selected={row.event.id === selectedEventId}
            onSelect={row.linked ? onSelect : undefined}
          />
        ))}
      </Flex>
    );

  return (
    <Collapse
      size="small"
      defaultActiveKey={["events"]}
      items={[{ key: "events", label: t("dashboard:events.title"), children: list }]}
    />
  );
}
