// The live map's legend (FR-DASH-01): vehicle colours by status, stop shapes by call type,
// the two rider badges, the planned-route line and the grey of what a service suspension
// pauses (FR-ADM-03). It sits over the map's lower-left corner
// and can be folded away.
import "./layers.css";

import { DownOutlined, UpOutlined } from "@ant-design/icons";
import { Button, Card, Flex, Typography } from "antd";
import { useState } from "react";

import { useT } from "../i18n/useT";
import { StopMark } from "./StopMark";
import {
  DESTINATION_COLOR,
  STOP_KINDS,
  VEHICLE_COLORS,
  VEHICLE_STATUSES,
  WAITING_COLOR,
} from "./style";

function Swatch({ color, shape }: { color: string; shape: "arrow" | "line" | "badge" }) {
  if (shape === "line") {
    return <span style={{ width: 18, borderTop: `3px dashed ${color}` }} aria-hidden />;
  }
  if (shape === "badge") {
    return (
      <span style={{ width: 18, height: 12, borderRadius: 6, background: color }} aria-hidden />
    );
  }
  return (
    <svg viewBox="0 0 24 24" width={16} height={16} aria-hidden style={{ fill: color }}>
      <path d="M12 2 20 21 12 16.5 4 21Z" />
    </svg>
  );
}

export function MapLegend() {
  const { t } = useT();
  const [open, setOpen] = useState(true);

  return (
    <Card
      size="small"
      style={{ position: "absolute", left: 12, bottom: 28, zIndex: 1000, maxWidth: 230 }}
      styles={{ body: { padding: open ? 10 : 4 } }}
    >
      <Flex justify="space-between" align="center" gap={8}>
        <Typography.Text strong>{t("dashboard:legend.title")}</Typography.Text>
        <Button
          type="text"
          size="small"
          icon={open ? <DownOutlined /> : <UpOutlined />}
          aria-label={t(open ? "dashboard:legend.hide" : "dashboard:legend.show")}
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        />
      </Flex>
      {open && (
        <Flex vertical gap={4} style={{ marginTop: 6, fontSize: 12 }}>
          {VEHICLE_STATUSES.map((status) => (
            <Flex key={status} align="center" gap={8}>
              <Swatch color={VEHICLE_COLORS[status]} shape="arrow" />
              {t(`dashboard:status.${status}`)}
            </Flex>
          ))}
          {STOP_KINDS.map((kind) => (
            <Flex key={kind} align="center" gap={8}>
              <StopMark kind={kind} />
              {t(`dashboard:stopType.${kind}`)}
            </Flex>
          ))}
          <Flex align="center" gap={8}>
            <Swatch color={WAITING_COLOR} shape="badge" />
            {t("dashboard:legend.waiting")}
          </Flex>
          <Flex align="center" gap={8}>
            <Swatch color={DESTINATION_COLOR} shape="badge" />
            {t("dashboard:legend.destination")}
          </Flex>
          <Flex align="center" gap={8}>
            <Swatch color={VEHICLE_COLORS.in_service} shape="line" />
            {t("dashboard:legend.route")}
          </Flex>
          <Flex align="center" gap={8}>
            <span className="orrery-suspended" style={{ display: "inline-flex" }}>
              <Swatch color={VEHICLE_COLORS.in_service} shape="arrow" />
            </span>
            {t("dashboard:legend.suspended")}
          </Flex>
        </Flex>
      )}
    </Card>
  );
}
