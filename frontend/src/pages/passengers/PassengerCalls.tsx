// A passenger's call history (FR-PAX-03): newest first, 10 per page, with the booking type,
// status, pickup and drop-off stops and the vehicle.
import { Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useAllStops, usePassengerCalls } from "../../api/queries";
import type { Call, Region } from "../../api/types";
import { ErrorState } from "../../components/states/ErrorState";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { CallStatusChip } from "../support/CallStatusChip";
import { stopLabel } from "../support/stops";

export function PassengerCalls({ region, passengerId }: { region: Region; passengerId: string }) {
  const { t, i18n } = useT();
  const [page, setPage] = useState(1);
  const calls = usePassengerCalls(region.id, passengerId, page);
  const stops = useAllStops(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const stop = (id: string) => stopLabel(stops.data, id, i18n.language, region.default_locale);

  if (calls.isError) {
    return <ErrorState error={calls.error} onRetry={() => void calls.refetch()} />;
  }
  const columns: ColumnsType<Call> = [
    {
      key: "requested_at",
      title: t("passengers:calls.requestedAt"),
      render: (_value, call) => formatDateTime(call.requested_at, ctx),
    },
    {
      key: "booking_type",
      title: t("passengers:calls.bookingType"),
      render: (_value, call) => t(`support:call.bookingType.${call.booking_type}`),
    },
    {
      key: "status",
      title: t("passengers:calls.status"),
      render: (_value, call) => <CallStatusChip status={call.status} />,
    },
    {
      key: "route",
      title: t("passengers:calls.route"),
      render: (_value, call) => `${stop(call.pickup_stop_id)} → ${stop(call.dropoff_stop_id)}`,
    },
    {
      key: "vehicle",
      title: t("passengers:calls.vehicle"),
      render: (_value, call) => call.vehicle_name ?? EMPTY_VALUE,
    },
  ];
  return (
    <Table<Call>
      aria-label={t("passengers:calls.title")}
      rowKey="id"
      size="small"
      columns={columns}
      dataSource={calls.data?.items ?? []}
      loading={calls.isFetching}
      locale={{ emptyText: t("passengers:calls.empty") }}
      scroll={{ x: "max-content" }}
      pagination={{
        current: page,
        pageSize: 10,
        total: calls.data?.total ?? 0,
        showSizeChanger: false,
        hideOnSinglePage: true,
        onChange: setPage,
      }}
    />
  );
}
