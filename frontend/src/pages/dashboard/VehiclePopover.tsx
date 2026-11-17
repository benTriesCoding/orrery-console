// What clicking a vehicle on the live map shows (FR-DASH-04): its name, plate, driver, status,
// riders on board, riders assigned and still waiting, the next stop, and a link to the
// vehicle's trip history. Everything comes from the live state, so the popover keeps itself
// up to date while it is open. Driver: name only (the live feed carries no contact data).
import { Badge, Descriptions, Typography } from "antd";
import { Link } from "react-router";

import { useAllStops } from "../../api/queries";
import type { Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { useLive } from "../../live/liveContext";
import { VEHICLE_COLORS } from "../../map/style";

/** The trip history list (Phase 5) opened for one vehicle. */
function tripHistoryPath(vehicleId: string): string {
  return `/operations/history?vehicle_id=${encodeURIComponent(vehicleId)}`;
}

const NOTHING = "—";

export function VehiclePopover({ vehicleId, region }: { vehicleId: string; region: Region }) {
  const { t, i18n } = useT();
  const { data } = useLive();
  const stops = useAllStops(region.id).data;
  const user = useCurrentUser();

  const vehicle = data?.vehicles[vehicleId];
  const state = data?.states[vehicleId];
  if (!vehicle || !state) {
    return null;
  }
  const driver = state.driver_id ? data.drivers[state.driver_id] : undefined;
  const nextStopId = state.next_stop_id ?? state.planned_stop_ids?.[0];
  const nextStop = nextStopId ? stops?.find((stop) => stop.id === nextStopId) : undefined;

  return (
    <div className="orrery-vehicle-popover">
      <Typography.Title level={5} style={{ margin: "0 0 8px" }}>
        {vehicle.display_name}
      </Typography.Title>
      <Descriptions
        size="small"
        column={1}
        colon={false}
        styles={{ label: { whiteSpace: "nowrap" } }}
        items={[
          { key: "plate", label: t("dashboard:vehicle.plate"), children: vehicle.plate_number },
          {
            key: "driver",
            label: t("dashboard:vehicle.driver"),
            children: driver?.name ?? NOTHING,
          },
          {
            key: "status",
            label: t("dashboard:vehicle.status"),
            children: (
              <Badge
                color={VEHICLE_COLORS[state.status]}
                text={t(`dashboard:status.${state.status}`)}
              />
            ),
          },
          {
            key: "onBoard",
            label: t("dashboard:vehicle.onBoard"),
            children: `${state.onboard_count} / ${vehicle.capacity}`,
          },
          {
            key: "waiting",
            label: t("dashboard:vehicle.waiting"),
            children: state.assigned_waiting_count,
          },
          {
            key: "nextStop",
            label: t("dashboard:vehicle.nextStop"),
            children: nextStop
              ? `${nextStop.code} · ${localizedText(nextStop.name, i18n.language, region.default_locale)}`
              : NOTHING,
          },
        ]}
      />
      {user.permissions.includes("operations.view") && (
        <Link to={tripHistoryPath(vehicle.id)} style={{ display: "inline-block", marginTop: 8 }}>
          {t("dashboard:vehicle.tripHistory")}
        </Link>
      )}
    </div>
  );
}
