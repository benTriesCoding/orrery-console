// The permission editor (FR-USER-03, D-142 to D-144): one account's modules x actions in a
// drawer. A ticked box is something the account may do; a cell without a box is an action
// the module does not have. A row that differs from the role's defaults is marked Custom and
// can go back to the default. Save sends the rows that differ (permissionGrid.ts). Your own
// account, and users without accounts.edit, see the grid read-only.
import { Alert, App as AntApp, Button, Checkbox, Drawer, Flex, Table, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useState } from "react";

import { useAccountPermissions, useSetAccountPermissions } from "../../api/queries";
import type { AdminAccount, ModulePermissions, PermissionAction } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { StatusChip } from "../../components/list/StatusChip";
import { QueryView } from "../../components/states/QueryView";
import { EMPTY_VALUE } from "../../format";
import { useT } from "../../i18n/useT";
import {
  ACTIONS,
  defaultsOf,
  hasChanges,
  isCustom,
  type Ticked,
  tickedFrom,
  toggle,
  toPermissionsIn,
} from "./permissionGrid";

interface PermissionsDrawerProps {
  open: boolean;
  /** The account whose permissions are shown (kept while the drawer closes). */
  account: AdminAccount | null;
  /** May change them: accounts.edit, and not your own account. */
  canEdit: boolean;
  /** The logged-in user's own account: shown read-only with a note. */
  isOwn: boolean;
  onClose: () => void;
}

export function PermissionsDrawer({
  open,
  account,
  canEdit,
  isOwn,
  onClose,
}: PermissionsDrawerProps) {
  const { t } = useT();
  const { message, modal } = AntApp.useApp();
  const grid = useAccountPermissions(open ? account?.id : undefined);
  const save = useSetAccountPermissions();
  // The user's ticks; null = as the server sent them (also after closing).
  const [edited, setEdited] = useState<Ticked | null>(null);
  const rows = grid.data?.modules ?? [];
  const ticked = edited ?? tickedFrom(rows);
  const readOnly = !canEdit || isOwn;
  const changed = hasChanges(rows, ticked);

  const close = () => {
    setEdited(null);
    onClose();
  };
  const requestClose = () => {
    if (readOnly || !changed) {
      close();
      return;
    }
    modal.confirm({
      title: t("list:form.unsavedTitle"),
      content: t("list:form.unsavedText"),
      okText: t("list:form.discard"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.keepEditing"),
      onOk: close,
    });
  };

  const submit = async () => {
    if (!account) {
      return;
    }
    try {
      await save.mutateAsync({ id: account.id, body: toPermissionsIn(rows, ticked) });
      void message.success(t("accounts:permissions.saved", { name: account.display_name }));
      close();
    } catch (error) {
      void message.error(errorText(error, t));
    }
  };

  const setRow = (row: ModulePermissions, actions: PermissionAction[]) =>
    setEdited({ ...ticked, [row.module]: actions });

  const moduleName = (row: ModulePermissions) => t(`accounts:permissions.module.${row.module}`);
  const columns: ColumnsType<ModulePermissions> = [
    {
      key: "module",
      title: t("accounts:permissions.column.module"),
      render: (_value, row) => moduleName(row),
    },
    ...ACTIONS.map((action) => ({
      key: action,
      title: t(`accounts:permissions.action.${action}`),
      align: "center" as const,
      render: (_value: unknown, row: ModulePermissions) =>
        row.available.includes(action) ? (
          <Checkbox
            aria-label={t("accounts:permissions.cell", {
              module: moduleName(row),
              action: t(`accounts:permissions.action.${action}`),
            })}
            checked={(ticked[row.module] ?? []).includes(action)}
            disabled={readOnly}
            onChange={(event) =>
              setRow(row, toggle(row, ticked[row.module] ?? [], action, event.target.checked))
            }
          />
        ) : (
          <Typography.Text type="secondary" aria-hidden>
            {EMPTY_VALUE}
          </Typography.Text>
        ),
    })),
    {
      key: "setting",
      title: t("accounts:permissions.column.setting"),
      render: (_value, row) =>
        isCustom(row, ticked) ? (
          <Flex align="center" gap={4} wrap>
            <StatusChip tone="caution">{t("accounts:permissions.custom")}</StatusChip>
            {!readOnly && (
              <Button
                type="link"
                size="small"
                aria-label={t("accounts:permissions.resetRowLabel", { module: moduleName(row) })}
                onClick={() => setRow(row, [...row.defaults])}
              >
                {t("accounts:permissions.resetRow")}
              </Button>
            )}
          </Flex>
        ) : (
          <StatusChip tone="neutral">{t("accounts:permissions.default")}</StatusChip>
        ),
    },
  ];

  return (
    <Drawer
      open={open}
      title={account ? t("accounts:permissions.title", { name: account.display_name }) : null}
      width={880}
      onClose={requestClose}
      destroyOnHidden
      footer={
        readOnly ? null : (
          <Flex justify="space-between" gap={8} wrap>
            <Button
              disabled={rows.every((row) => !isCustom(row, ticked))}
              onClick={() => setEdited(defaultsOf(rows))}
            >
              {t("accounts:permissions.resetAll")}
            </Button>
            <Flex gap={8}>
              <Button onClick={requestClose}>{t("list:form.cancel")}</Button>
              <Button
                type="primary"
                disabled={!changed}
                loading={save.isPending}
                onClick={() => void submit()}
              >
                {t("list:form.save")}
              </Button>
            </Flex>
          </Flex>
        )
      }
    >
      <QueryView query={grid} isEmpty={() => false}>
        {(data) => (
          <Flex vertical gap={16}>
            {isOwn && <Alert type="info" showIcon message={t("accounts:permissions.own")} />}
            <Typography.Paragraph type="secondary" style={{ margin: 0 }}>
              {t("accounts:permissions.intro", { role: t(`shell:role.${data.role}`) })}
            </Typography.Paragraph>
            <Table<ModulePermissions>
              rowKey="module"
              size="small"
              pagination={false}
              columns={columns}
              dataSource={data.modules}
              scroll={{ x: "max-content" }}
            />
          </Flex>
        )}
      </QueryView>
    </Drawer>
  );
}
