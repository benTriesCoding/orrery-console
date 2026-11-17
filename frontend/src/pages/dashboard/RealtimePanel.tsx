// The Real-time panel (FR-DASH-06): every vehicle of the region with its riders on board,
// riders assigned and still waiting, and a status chip — Live (in service, idle or
// returning), On break or Offline. Track centres the map on the vehicle and follows it;
// pressing it again (or dragging the map) stops. Updates with every live message.
import { AimOutlined } from "@ant-design/icons";
import { Button, Collapse, Flex, Tag, Typography } from "antd";
import { useMemo } from "react";

import type { LiveStatus } from "../../api/types";
import { useT } from "../../i18n/useT";
import { useLive } from "../../live/liveContext";

type Chip = "live" | "on_break" | "offline";

const CHIP_OF: Record<LiveStatus, Chip> = {
  in_service: "live",
  idle: "live",
  returning: "live",
  on_break: "on_break",
  offline: "offline",
};

const CHIP_COLOR: Record<Chip, string> = {
  live: "success",
  on_break: "warning",
  offline: "default",
};

interface RealtimePanelProps {
  trackedVehicleId: string | null;
  onTrack: (vehicleId: string | null) => void;
}

export function RealtimePanel({ trackedVehicleId, onTrack }: RealtimePanelProps) {
  const { t, i18n } = useT();
  const { data } = useLive();

  const rows = useMemo(() => {
    if (!data) {
      return [];
    }
    return Object.values(data.states)
      .flatMap((state) => {
        const vehicle = data.vehicles[state.vehicle_id];
        return vehicle ? [{ vehicle, state }] : [];
      })
      .sort((a, b) => a.vehicle.display_name.localeCompare(b.vehicle.display_name, i18n.language));
  }, [data, i18n.language]);

  const list =
    rows.length === 0 ? (
      <Typography.Text type="secondary">{t("dashboard:realtime.empty")}</Typography.Text>
    ) : (
      <Flex vertical gap={4} role="list" aria-label={t("dashboard:realtime.title")}>
        {rows.map(({ vehicle, state }) => {
          const chip = CHIP_OF[state.status];
          const tracking = trackedVehicleId === vehicle.id;
          const name = vehicle.display_name;
          return (
            <Flex
              key={vehicle.id}
              role="listitem"
              align="center"
              gap={8}
              style={{ padding: "4px 0", borderBottom: "1px solid rgb(0 0 0 / 6%)" }}
            >
              <Flex vertical style={{ flex: 1, minWidth: 0 }}>
                <Flex align="center" gap={6}>
                  <Typography.Text strong>{name}</Typography.Text>
                  <Tag color={CHIP_COLOR[chip]} style={{ marginInlineEnd: 0 }}>
                    {t(`dashboard:realtime.chip.${chip}`)}
                  </Tag>
                </Flex>
                <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                  {t("dashboard:realtime.onBoard", { count: state.onboard_count })}
                  {" · "}
                  {t("dashboard:realtime.waiting", { count: state.assigned_waiting_count })}
                </Typography.Text>
              </Flex>
              <Button
                size="small"
                type={tracking ? "primary" : "default"}
                icon={<AimOutlined />}
                aria-pressed={tracking}
                aria-label={t(
                  tracking ? "dashboard:realtime.stopLabel" : "dashboard:realtime.trackLabel",
                  { name },
                )}
                onClick={() => onTrack(tracking ? null : vehicle.id)}
              >
                {t(tracking ? "dashboard:realtime.stop" : "dashboard:realtime.track")}
              </Button>
            </Flex>
          );
        })}
      </Flex>
    );

  return (
    <Collapse
      size="small"
      defaultActiveKey={["realtime"]}
      items={[{ key: "realtime", label: t("dashboard:realtime.title"), children: list }]}
    />
  );
}
