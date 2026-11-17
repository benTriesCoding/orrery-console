// "No data" (FR-SHELL-08): shown when a view loaded fine but has nothing to show. Also used
// for Ant Design's own empty states (tables, dropdowns) via ConfigGate, so the text always
// comes from our translations.
import { Empty } from "antd";
import type { ReactNode } from "react";

import { useT } from "../../i18n/useT";

export function EmptyState({ description }: { description?: ReactNode }) {
  const { t } = useT();
  return (
    <Empty
      image={Empty.PRESENTED_IMAGE_SIMPLE}
      description={description ?? t("common:state.empty")}
      style={{ padding: 24 }}
    />
  );
}
