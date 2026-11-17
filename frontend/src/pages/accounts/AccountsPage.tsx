// Accounts > Admin accounts (FR-USER-01/02): every console account with filters (role, region,
// search by username or name), status tabs (Active / Inactive), a sortable paged table with
// the total, and a drawer to register an account, edit it, deactivate or activate it and reset
// its password. Accounts are not region-scoped (D-131): the list is the same in every region;
// the region filter shows the accounts that may work in a region (administrators always do).
//
// accounts.create shows Register, accounts.edit makes the drawer editable (requirements 8.1: only
// administrators have either). The Permissions column (FR-USER-01 "Edit permissions") marks
// accounts with their own permissions and opens the permission editor (FR-USER-03).
import { PlusOutlined } from "@ant-design/icons";
import { Button, Flex } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useAccounts, useRegions } from "../../api/queries";
import type { AccountListQuery, AdminAccount, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusChip } from "../../components/list/StatusChip";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { localizedText } from "../../i18n/localized";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { AccountDrawer, AccountStatusChips } from "./AccountDrawer";
import { ACCOUNT_STATUSES, ROLES } from "./accountForm";
import { PermissionsDrawer } from "./PermissionsDrawer";

const LIST_OPTIONS: ListOptions = { filterKeys: ["role", "region", "is_active"] };

/** The drawer and what it shows: an account, or null for a new one (kept while it closes). */
interface DrawerState {
  open: boolean;
  account: AdminAccount | null;
}

function Accounts({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as AccountListQuery;
  const accounts = useAccounts(query);
  const regions = useRegions();
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, account: null });
  const [permissions, setPermissions] = useState<DrawerState>({ open: false, account: null });

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const canCreate = user.permissions.includes("accounts.create");
  const canEdit = user.permissions.includes("accounts.edit");

  const regionList = regions.data ?? [];
  const regionName = (id: string) => {
    const found = regionList.find((item) => item.id === id);
    return found ? localizedText(found.name, i18n.language, found.default_locale) : id;
  };
  const regionsOf = (account: AdminAccount) =>
    account.role === "admin"
      ? t("accounts:allRegions")
      : account.region_ids.map(regionName).join(", ") || EMPTY_VALUE;

  const columns: ColumnsType<AdminAccount> = [
    {
      key: "username",
      title: t("accounts:field.username"),
      dataIndex: "username",
      sorter: true,
    },
    {
      key: "role",
      title: t("accounts:field.role"),
      sorter: true,
      render: (_value, account) => t(`shell:role.${account.role}`),
    },
    {
      key: "affiliation",
      title: t("accounts:field.affiliation"),
      render: (_value, account) => account.affiliation_operator_name ?? EMPTY_VALUE,
    },
    {
      key: "display_name",
      title: t("accounts:field.displayName"),
      dataIndex: "display_name",
      sorter: true,
    },
    { key: "regions", title: t("accounts:field.regions"), render: (_v, a) => regionsOf(a) },
    {
      key: "status",
      title: t("accounts:field.status"),
      render: (_value, account) => <AccountStatusChips account={account} />,
    },
    {
      key: "created_at",
      title: t("accounts:field.registeredAt"),
      sorter: true,
      render: (_value, account) => formatDateTime(account.created_at, ctx, { style: "date" }),
    },
    {
      key: "permissions",
      title: t("accounts:field.permissions"),
      render: (_value, account) => (
        <Flex align="center" gap={4} wrap>
          {account.custom_permissions && (
            <StatusChip tone="caution">{t("accounts:permissions.custom")}</StatusChip>
          )}
          <Button
            type="link"
            size="small"
            aria-label={t("accounts:permissions.openLabel", { name: account.display_name })}
            onClick={(event) => {
              event.stopPropagation(); // not the row's click (the account drawer)
              setPermissions({ open: true, account });
            }}
          >
            {canEdit && account.id !== user.id
              ? t("accounts:permissions.edit")
              : t("accounts:permissions.view")}
          </Button>
        </Flex>
      ),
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
              name: "role",
              label: t("accounts:field.role"),
              options: ROLES.map((value) => ({ value, label: t(`shell:role.${value}`) })),
              width: 150,
            },
            {
              name: "region",
              label: t("accounts:field.region"),
              options: regionList.map((item) => ({ value: item.id, label: regionName(item.id) })),
              width: 180,
            },
          ]}
          searchFields={[
            { value: "username", label: t("accounts:field.username") },
            { value: "display_name", label: t("accounts:field.displayName") },
          ]}
        />
      }
      tabs={
        <StatusTabs
          label={t("accounts:field.status")}
          value={list.state.filters.is_active}
          options={ACCOUNT_STATUSES.map((value) => ({
            value,
            label: t(`accounts:status.${value === "true" ? "active" : "inactive"}`),
          }))}
          onChange={(is_active) =>
            list.search({ ...list.state, filters: { ...list.state.filters, is_active } })
          }
        />
      }
      actions={
        canCreate && (
          <Button
            type="primary"
            icon={<PlusOutlined />}
            // The form chooses among the regions: wait for them (as on the fleet pages, D-130).
            loading={regions.isPending}
            onClick={() => setDrawer({ open: true, account: null })}
          >
            {t("list:toolbar.register")}
          </Button>
        )
      }
      overlays={
        <>
          <AccountDrawer
            open={drawer.open}
            account={drawer.account}
            regions={regionList}
            currentRegionId={region.id}
            ownId={user.id}
            canEdit={drawer.account ? canEdit : canCreate}
            onChanged={(account) => setDrawer({ open: true, account })}
            onClose={() => setDrawer((current) => ({ ...current, open: false }))}
          />
          <PermissionsDrawer
            open={permissions.open}
            account={permissions.account}
            canEdit={canEdit}
            isOwn={permissions.account?.id === user.id}
            onClose={() => setPermissions((current) => ({ ...current, open: false }))}
          />
        </>
      }
    >
      <DataTable<AdminAccount>
        label={t("shell:page.adminAccounts")}
        query={accounts}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(account) => setDrawer({ open: true, account })}
      />
    </ListPage>
  );
}

export function AccountsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Accounts region={region} />;
}
