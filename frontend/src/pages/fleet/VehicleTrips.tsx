// The last 20 trips of a vehicle, below its form in the drawer (FR-FLEET-06), with a link
// to all of them in Trip history. Shown only to users who may see operations.
import { Flex, Table, Typography } from "antd";
import { Link } from "react-router";

import { useAllStops, useTrips } from "../../api/queries";
import type { Region, Trip } from "../../api/types";
import { ErrorState } from "../../components/states/ErrorState";
import { formatContextFor, formatDateTime, formatDistance } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";

const LAST_TRIPS = 20;

export function VehicleTrips({ vehicleId, region }: { vehicleId: string; region: Region }) {
  const { t, i18n } = useT();
  const ctx = formatContextFor(region, i18n.language);
  const trips = useTrips(region.id, {
    vehicle_id: vehicleId,
    page_size: LAST_TRIPS,
    sort: "started_at:desc",
  });
  const stops = useAllStops(region.id);
  const stopCode = (id: string) => {
    const stop = stops.data?.find((item) => item.id === id);
    return stop ? stop.code : id;
  };
  const stopName = (id: string) => {
    const stop = stops.data?.find((item) => item.id === id);
    return stop ? localizedText(stop.name, i18n.language, region.default_locale) : "";
  };

  return (
    <Flex vertical gap={8} style={{ marginTop: 24 }}>
      <Flex justify="space-between" align="baseline">
        <Typography.Title level={5} style={{ margin: 0 }}>
          {t("fleet:vehicle.trips.title")}
        </Typography.Title>
        <Link to={`/operations/history?vehicle_id=${encodeURIComponent(vehicleId)}`}>
          {t("fleet:vehicle.trips.open")}
        </Link>
      </Flex>
      {trips.isError ? (
        <ErrorState error={trips.error} onRetry={() => void trips.refetch()} />
      ) : (
        <Table<Trip>
          aria-label={t("fleet:vehicle.trips.title")}
          rowKey="id"
          size="small"
          pagination={false}
          loading={trips.isFetching}
          dataSource={trips.data?.items ?? []}
          locale={{ emptyText: t("fleet:vehicle.trips.empty") }}
          columns={[
            {
              key: "time",
              title: t("fleet:vehicle.trips.time"),
              render: (_value, trip) =>
                `${formatDateTime(trip.started_at, ctx)} – ${formatDateTime(trip.ended_at, ctx, {
                  style: "time",
                })}`,
            },
            {
              key: "route",
              title: t("fleet:vehicle.trips.route"),
              render: (_value, trip) => (
                <span title={`${stopName(trip.from_stop_id)} → ${stopName(trip.to_stop_id)}`}>
                  {stopCode(trip.from_stop_id)} → {stopCode(trip.to_stop_id)}
                </span>
              ),
            },
            {
              key: "distance",
              title: t("fleet:vehicle.trips.distance"),
              align: "right",
              render: (_value, trip) => formatDistance(trip.distance_m, ctx),
            },
          ]}
        />
      )}
    </Flex>
  );
}
