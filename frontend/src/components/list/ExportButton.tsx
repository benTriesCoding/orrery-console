// "Export to Excel" (FR-LIST-04): downloads the current filtered list. The server names the
// file; a toast confirms it, or explains why it failed (e.g. more than 50,000 rows). A page
// exporting another format names the button with `label` (e.g. "Export GeoJSON").
import { DownloadOutlined } from "@ant-design/icons";
import { App as AntApp, Button } from "antd";
import { useState } from "react";

import { useT } from "../../i18n/useT";
import { errorText } from "./fieldErrors";

interface ExportButtonProps {
  onExport: () => Promise<string>;
  /** The button's text; default "Export to Excel". */
  label?: string;
}

export function ExportButton({ onExport, label }: ExportButtonProps) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const [busy, setBusy] = useState(false);

  const run = async () => {
    setBusy(true);
    try {
      const file = await onExport();
      void message.success(t("list:toolbar.exported", { file }));
    } catch (error) {
      void message.error(errorText(error, t));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Button icon={<DownloadOutlined />} loading={busy} onClick={() => void run()}>
      {label ?? t("list:toolbar.export")}
    </Button>
  );
}
