// The side panel of the trip replay: the summary of the window (FR-OPS-06: drivers and total
// distance) and the timeline of what happened at the stops (FR-OPS-07): time, type chip,
// vehicle, passenger IDs, stop and, for departures, where the vehicle headed. Selecting an
// entry (click, or Enter) centres the map on its stop (FR-OPS-08).
import { Card, Descriptions, Flex, Typography } from "antd";
import { memo } from "react";

import type { LiveEvent, Region, Stop, TripReplay } from "../../api/types";
import { StatusChip } from "../../components/list/StatusChip";
import { EMPTY_VALUE, type FormatContext, formatDateTime, formatDistance } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { driverNames, isTimelineType, TIMELINE_TONES } from "./replay";

interface ReplayPanelProps {
  replay: TripReplay;
  vehicleName: string;
  region: Region;
  ctx: FormatContext;
  stopsById: ReadonlyMap<string, Stop>;
  selectedEventId: string | null;
  onSelect: (event: LiveEvent) => void;
}

export function ReplayPanel({
  replay,
  vehicleName,
  region,
  ctx,
  stopsById,
  selectedEventId,
  onSelect,
}: ReplayPanelProps) {
  const { t, i18n } = useT();
  const stopLabel = (id: string | null | undefined) => {
    const stop = id ? stopsById.get(id) : undefined;
    return stop
      ? `${stop.code} · ${localizedText(stop.name, i18n.language, region.default_locale)}`
      : EMPTY_VALUE;
  };
  const drivers = driverNames(replay);
  const windowText = t("operations:replay.windowText", {
    date: formatDateTime(replay.start, ctx, { style: "date" }),
    from: formatDateTime(replay.start, ctx, { style: "time" }),
    to: formatDateTime(replay.end, ctx, { style: "time" }),
  });

  return (
    <Flex vertical gap={12} style={{ minHeight: 0 }}>
      <Card size="small" title={t("operations:replay.summary.title")}>
        <Descriptions
          size="small"
          column={1}
          items={[
            {
              key: "vehicle",
              label: t("operations:replay.summary.vehicle"),
              children: vehicleName,
            },
            { key: "window", label: t("operations:replay.summary.window"), children: windowText },
            {
              key: "drivers",
              label: t("operations:replay.summary.drivers"),
              children: drivers.length > 0 ? drivers.join(", ") : EMPTY_VALUE,
            },
            {
              key: "distance",
              label: t("operations:replay.summary.distance"),
              children: formatDistance(replay.distance_m, ctx),
            },
            {
              key: "trips",
              label: t("operations:replay.summary.trips"),
              children: replay.trips.length,
            },
          ]}
        />
      </Card>
      <Card
        size="small"
        title={t("operations:replay.timeline.title")}
        style={{ flex: 1, minHeight: 0, display: "flex", flexDirection: "column" }}
        styles={{ body: { overflowY: "auto", flex: 1, minHeight: 0 } }}
      >
        <Flex vertical gap={2} role="list" aria-label={t("operations:replay.timeline.title")}>
          {replay.events.map((event) => (
            <TimelineEntry
              key={event.id}
              event={event}
              time={formatDateTime(event.ts, ctx, { style: "timeSeconds" })}
              vehicleName={vehicleName}
              stop={stopLabel(event.stop_id)}
              selected={event.id === selectedEventId}
              onSelect={onSelect}
            />
          ))}
        </Flex>
      </Card>
    </Flex>
  );
}

interface TimelineEntryProps {
  event: LiveEvent;
  time: string;
  vehicleName: string;
  stop: string;
  selected: boolean;
  onSelect: (event: LiveEvent) => void;
}

const TimelineEntry = memo(function TimelineEntry({
  event,
  time,
  vehicleName,
  stop,
  selected,
  onSelect,
}: TimelineEntryProps) {
  const { t } = useT();
  const nextStop = event.params?.next_stop;
  return (
    <div
      role="listitem"
      tabIndex={0}
      aria-current={selected || undefined}
      onClick={() => onSelect(event)}
      onKeyDown={(keyEvent) => {
        if (keyEvent.key === "Enter" || keyEvent.key === " ") {
          keyEvent.preventDefault();
          onSelect(event);
        }
      }}
      style={{
        display: "flex",
        gap: 8,
        padding: "6px 8px",
        borderRadius: 4,
        cursor: "pointer",
        background: selected ? "rgb(15 118 110 / 12%)" : undefined,
      }}
    >
      <Typography.Text
        type="secondary"
        style={{ fontSize: 12, whiteSpace: "nowrap", fontVariantNumeric: "tabular-nums" }}
      >
        {time}
      </Typography.Text>
      <Flex vertical gap={2} style={{ minWidth: 0 }}>
        <Flex gap={6} align="center" wrap>
          {isTimelineType(event.type) && (
            <StatusChip tone={TIMELINE_TONES[event.type]}>
              {t(`operations:replay.type.${event.type}`)}
            </StatusChip>
          )}
          <Typography.Text strong style={{ fontSize: 12 }}>
            {vehicleName}
          </Typography.Text>
        </Flex>
        <Typography.Text style={{ fontSize: 12 }}>{stop}</Typography.Text>
        {typeof nextStop === "string" && nextStop !== "" && (
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {t("operations:replay.timeline.toward", { stop: nextStop })}
          </Typography.Text>
        )}
        {(event.passenger_ids ?? []).length > 0 && (
          <Flex gap={4} wrap>
            {(event.passenger_ids ?? []).map((id) => (
              <Typography.Text key={id} code style={{ fontSize: 11 }}>
                {id}
              </Typography.Text>
            ))}
          </Flex>
        )}
      </Flex>
    </div>
  );
});
