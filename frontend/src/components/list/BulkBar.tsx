// The actions on the checked rows of a list (FR-LIST-08): how many are checked, the page's
// buttons for them, and Uncheck all. Shown between the toolbar and the table (ListPage's
// `bulk`) only while a row is checked.
import { Button, Flex, theme, Typography } from "antd";
import type { ReactNode } from "react";

import { useT } from "../../i18n/useT";

interface BulkBarProps {
  count: number;
  onClear: () => void;
  /** The buttons, e.g. Turn ON, Turn OFF, Delete. */
  children: ReactNode;
}

export function BulkBar({ count, onClear, children }: BulkBarProps) {
  const { t } = useT();
  const { token } = theme.useToken();
  if (count === 0) {
    return null;
  }
  return (
    <Flex
      role="toolbar"
      aria-label={t("list:bulk.label")}
      align="center"
      gap={8}
      wrap
      style={{
        padding: "8px 12px",
        marginBottom: 12,
        borderRadius: token.borderRadius,
        background: token.colorFillTertiary,
      }}
    >
      <Typography.Text strong aria-live="polite">
        {t("list:bulk.checked", { count })}
      </Typography.Text>
      <Flex gap={8} wrap>
        {children}
      </Flex>
      <Button type="link" size="small" onClick={onClear} style={{ marginLeft: "auto" }}>
        {t("list:bulk.clear")}
      </Button>
    </Flex>
  );
}
