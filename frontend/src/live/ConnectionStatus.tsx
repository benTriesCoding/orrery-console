// How the live connection is doing (FR-DASH-09, requirements 7.3):
// - ConnectionIndicator: a small dot and word for the dashboard toolbar
//   (Live / Connecting… / Offline / Unavailable);
// - ConnectionBanner: a full-width warning once the connection has been lost for 5 s
//   ("Live connection lost — reconnecting…"), or an error when the server refused it.
import { Alert, Badge, type BadgeProps } from "antd";

import { useT } from "../i18n/useT";
import { useLive } from "./liveContext";

export function ConnectionIndicator() {
  const { t } = useT();
  const { connection } = useLive();

  let status: BadgeProps["status"] = "processing";
  let text = t("dashboard:connection.connecting");
  if (connection.status === "refused") {
    status = "default";
    text = t("dashboard:connection.unavailable");
  } else if (connection.lost) {
    status = "error";
    text = t("dashboard:connection.offline");
  } else if (connection.status === "live") {
    status = "success";
    text = t("dashboard:connection.live");
  }
  return <Badge status={status} text={text} data-status={connection.status} />;
}

export function ConnectionBanner() {
  const { t } = useT();
  const { connection } = useLive();

  if (connection.status === "refused") {
    return <Alert banner type="error" message={t("dashboard:connection.refused")} />;
  }
  if (connection.lost) {
    return <Alert banner type="warning" message={t("dashboard:connection.lost")} />;
  }
  return null;
}
