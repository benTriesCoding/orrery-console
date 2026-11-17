// "Download" for an operator's licence file (FR-FLEET-07 "license (view file)"). The file comes
// from the authorized endpoint GET /operators/{id}/license and is saved like an Excel export,
// never shown inside the console (NFR-SEC-05). Without a file it says so.
import { PaperClipOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Typography } from "antd";
import { type MouseEvent, useState } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import type { Operator } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { useT } from "../../i18n/useT";

export function LicenseDownload({ operator, regionId }: { operator: Operator; regionId: string }) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const [busy, setBusy] = useState(false);

  if (!operator.license_file_url) {
    return <Typography.Text type="secondary">{t("fleet:operator.license.none")}</Typography.Text>;
  }

  const download = async (event: MouseEvent) => {
    event.stopPropagation(); // in a table row: do not open the drawer as well
    setBusy(true);
    try {
      const file = await downloadFile(
        api.GET("/api/v1/operators/{operator_id}/license", {
          params: { path: { operator_id: operator.id }, query: { region_id: regionId } },
          parseAs: "blob",
        }),
      );
      void message.success(t("list:toolbar.exported", { file }));
    } catch (error) {
      void message.error(errorText(error, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button
      type="link"
      size="small"
      icon={<PaperClipOutlined />}
      loading={busy}
      onClick={(event) => void download(event)}
      aria-label={`${t("fleet:operator.license.download")} – ${operator.name}`}
      style={{ paddingInline: 0 }}
    >
      {t("fleet:operator.license.download")}
    </Button>
  );
}
