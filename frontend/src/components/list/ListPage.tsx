// The anatomy every list page shares (NFR-USE-01): the filter bar on top, then a toolbar
// (status tabs on the left; export, register and other actions on the right) above the table,
// and the actions on the checked rows (FR-LIST-08) between the two while any row is checked.
// Title and breadcrumbs come from the shell (PageRoute).
import { Card, Flex } from "antd";
import type { ReactNode } from "react";

interface ListPageProps {
  filters: ReactNode;
  /** Status tabs acting as a filter (FR-LIST-07), shown left of the actions. */
  tabs?: ReactNode;
  /** Toolbar buttons: Export to Excel, Register... */
  actions?: ReactNode;
  /** Actions on the checked rows (BulkBar), if the page has row checkboxes. */
  bulk?: ReactNode;
  /** The table. */
  children: ReactNode;
  /** Drawers and dialogs that belong to the page. */
  overlays?: ReactNode;
}

export function ListPage({ filters, tabs, actions, bulk, children, overlays }: ListPageProps) {
  return (
    <Flex vertical gap={16}>
      <Card size="small">{filters}</Card>
      <Card size="small">
        <Flex justify="space-between" align="center" gap={12} wrap style={{ marginBottom: 12 }}>
          <div style={{ minWidth: 0 }}>{tabs}</div>
          <Flex gap={8} wrap>
            {actions}
          </Flex>
        </Flex>
        {bulk}
        {children}
      </Card>
      {overlays}
    </Flex>
  );
}
