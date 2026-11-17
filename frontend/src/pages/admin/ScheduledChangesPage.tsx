// Administration > Scheduled changes (FR-ADM-01): files the console applies at a set time.
// Status tabs All / Scheduled / Applied (applied and failed ones); filters change type and a
// search in file name or reason; columns select, No., change type, file name, apply at,
// reason, registered, registered by (and the status once applied). Register (administration
// .create) opens RegisterChangeDrawer; a row opens the change with what it holds
// (ChangeDrawer). Changes still scheduled can be deleted, one by one or the checked ones
// (administration.delete); applied and failed ones stay as history.
import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Flex, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useScheduledChanges, useScheduledChangeWrites } from "../../api/queries";
import type { Region, ScheduledChange, ScheduledChangeListQuery } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { BulkBar } from "../../components/list/BulkBar";
import { DataTable } from "../../components/list/DataTable";
import { errorText } from "../../components/list/fieldErrors";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusChip } from "../../components/list/StatusChip";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useCheckedRows } from "../../components/list/useCheckedRows";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { ChangeDrawer } from "./ChangeDrawer";
import {
  failureText,
  OFFERED_TYPES,
  type OfferedType,
  STAGES,
  STATUS_TONES,
  summaryText,
} from "./changeText";
import { RegisterChangeDrawer } from "./RegisterChangeDrawer";

const LIST_OPTIONS: ListOptions = { filterKeys: ["stage", "change_type"] };

interface DrawerState {
  open: boolean;
  change: ScheduledChange | null;
}

function ScheduledChanges({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const user = useCurrentUser();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as ScheduledChangeListQuery;
  const changes = useScheduledChanges(region.id, query);
  const writes = useScheduledChangeWrites(region.id);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, change: null });
  const [registering, setRegistering] = useState(false);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const items = changes.data?.items ?? [];
  const can = (permission: string) => user.permissions.includes(permission);
  const canDelete = can("administration.delete");
  const types = OFFERED_TYPES.filter((type: OfferedType) =>
    type === "schedule" ? can("operations.edit") : can("map.create") && can("map.edit"),
  );
  const canRegister = can("administration.create") && types.length > 0;
  // Only scheduled changes can be deleted, so only they get a checkbox.
  const deletable = items.filter((change) => change.status === "scheduled");
  const checked = useCheckedRows(JSON.stringify(query), deletable);
  const stage = list.state.filters.stage;

  const deleteChecked = () => {
    const ids = checked.ids;
    modal.confirm({
      title: t("admin:changes.bulkDeleteTitle", { count: ids.length }),
      content: t("admin:changes.deleteText"),
      okText: t("admin:changes.delete"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          const result = await writes.bulkDelete.mutateAsync(ids);
          void message.success(t("admin:changes.bulkDeleted", { count: result.deleted ?? 0 }));
          checked.clear();
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  const columns: ColumnsType<ScheduledChange> = [
    {
      key: "change_type",
      title: t("admin:changes.field.type"),
      render: (_value, change) => (
        <div style={{ minWidth: 120 }}>
          <div>{t(`admin:changes.type.${change.change_type}`)}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {summaryText(change, t)}
          </Typography.Text>
        </div>
      ),
    },
    { key: "file_name", title: t("admin:changes.field.fileName"), dataIndex: "file_name" },
    {
      key: "apply_at",
      title: t("admin:changes.field.applyAt"),
      sorter: true,
      render: (_value, change) => formatDateTime(change.apply_at, ctx),
    },
    {
      key: "reason",
      title: t("admin:changes.field.reason"),
      render: (_value, change) => (
        <Typography.Text style={{ maxWidth: 220 }} ellipsis={{ tooltip: change.reason }}>
          {change.reason}
        </Typography.Text>
      ),
    },
    ...(stage === "scheduled"
      ? []
      : [
          {
            key: "status",
            title: t("admin:changes.field.status"),
            render: (_value: unknown, change: ScheduledChange) => (
              <Flex vertical gap={2} style={{ maxWidth: 220 }}>
                <span>
                  <StatusChip tone={STATUS_TONES[change.status]}>
                    {t(`admin:changes.status.${change.status}`)}
                  </StatusChip>
                </span>
                {change.failure && (
                  <Typography.Text type="danger" style={{ fontSize: 12 }}>
                    {failureText(change.failure, t)}
                  </Typography.Text>
                )}
              </Flex>
            ),
          },
        ]),
    {
      key: "created_at",
      title: t("admin:changes.field.registered"),
      sorter: true,
      render: (_value, change) => formatDateTime(change.created_at, ctx),
    },
    {
      key: "created_by",
      title: t("admin:changes.field.registeredBy"),
      render: (_value, change) => change.created_by_name ?? EMPTY_VALUE,
    },
  ];

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          selects={[
            {
              name: "change_type",
              label: t("admin:changes.field.type"),
              options: OFFERED_TYPES.map((value) => ({
                value,
                label: t(`admin:changes.type.${value}`),
              })),
            },
          ]}
          searchFields={[
            { value: "file_name", label: t("admin:changes.field.fileName") },
            { value: "reason", label: t("admin:changes.field.reason") },
          ]}
        />
      }
      tabs={
        <StatusTabs
          label={t("admin:changes.field.status")}
          value={stage}
          options={STAGES.map((value) => ({ value, label: t(`admin:changes.stage.${value}`) }))}
          onChange={(value) =>
            list.search({ ...list.state, filters: { ...list.state.filters, stage: value } })
          }
        />
      }
      actions={
        canRegister && (
          <Button type="primary" icon={<PlusOutlined />} onClick={() => setRegistering(true)}>
            {t("admin:changes.register")}
          </Button>
        )
      }
      bulk={
        canDelete && (
          <BulkBar count={checked.ids.length} onClear={checked.clear}>
            <Button danger size="small" icon={<DeleteOutlined />} onClick={deleteChecked}>
              {t("admin:changes.delete")}
            </Button>
          </BulkBar>
        )
      }
      overlays={
        <>
          <ChangeDrawer
            open={drawer.open}
            change={drawer.change}
            region={region}
            canDelete={canDelete}
            onClose={() => setDrawer((current) => ({ ...current, open: false }))}
          />
          {canRegister && (
            <RegisterChangeDrawer
              open={registering}
              region={region}
              types={[...types]}
              onClose={() => setRegistering(false)}
            />
          )}
        </>
      }
    >
      <DataTable<ScheduledChange>
        label={t("shell:page.scheduledChanges")}
        query={changes}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(change) => setDrawer({ open: true, change })}
        checked={
          canDelete
            ? {
                ids: checked.ids,
                onChange: checked.set,
                rowLabel: (change) => t("admin:changes.checkFor", { file: change.file_name }),
                selectable: (change) => change.status === "scheduled",
              }
            : undefined
        }
      />
    </ListPage>
  );
}

export function ScheduledChangesPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <ScheduledChanges key={region.id} region={region} />;
}
