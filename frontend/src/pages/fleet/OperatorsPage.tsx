// Fleet > Operators (FR-FLEET-07..09): the region's operators with search by name, a sortable
// paged table, Excel export, the licence file of each operator, and a drawer to register,
// view and edit an operator and upload its licence (PDF/JPG/PNG, at most 5 MB).
//
// What a user can do follows their permissions (requirements 8.1) and the provider's capability
// write_operators: fleet.export shows Export, fleet.create shows Register (not for operator
// accounts: they edit their own operator, which is the only one they see), fleet.edit makes
// the drawer editable. Phones are masked without pii.reveal (the server masks them).
import { PlusOutlined } from "@ant-design/icons";
import { Button } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useMetaConfig, useOperatorList } from "../../api/queries";
import type { Operator, OperatorListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { formatContextFor, formatDateTime, formatPhone } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { LicenseDownload } from "./LicenseDownload";
import { OperatorDrawer } from "./OperatorDrawer";

const LIST_OPTIONS: ListOptions = { filterKeys: [] };

/** The drawer and what it shows: an operator, or null for a new one (kept while it closes). */
interface DrawerState {
  open: boolean;
  operator: Operator | null;
}

function Operators({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as OperatorListQuery;
  const operators = useOperatorList(region.id, query);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, operator: null });

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const writable = meta.data?.provider.capabilities.write_operators ?? false;
  const canCreate = writable && can("fleet.create") && !user.affiliation_operator_id;
  const canEdit = writable && can("fleet.edit");

  const columns: ColumnsType<Operator> = [
    { key: "name", title: t("fleet:operator.field.name"), dataIndex: "name", sorter: true },
    { key: "address", title: t("fleet:operator.field.address"), dataIndex: "address" },
    {
      key: "phone",
      title: t("fleet:operator.field.phone"),
      render: (_value, operator) => formatPhone(operator.phone, ctx),
    },
    {
      key: "business_reg_no",
      title: t("fleet:operator.field.businessRegNo"),
      dataIndex: "business_reg_no",
    },
    {
      key: "license",
      title: t("fleet:operator.field.license"),
      render: (_value, operator) => <LicenseDownload operator={operator} regionId={region.id} />,
    },
    {
      key: "registered_at",
      title: t("fleet:operator.field.registeredAt"),
      sorter: true,
      render: (_value, operator) => formatDateTime(operator.registered_at, ctx, { style: "date" }),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/operators/export", {
        params: { query: { ...query, region_id: region.id } },
        parseAs: "blob",
      }),
    );

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          searchFields={[{ value: "name", label: t("fleet:operator.field.name") }]}
        />
      }
      actions={
        <>
          {can("fleet.export") && <ExportButton onExport={exportList} />}
          {canCreate && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              onClick={() => setDrawer({ open: true, operator: null })}
            >
              {t("list:toolbar.register")}
            </Button>
          )}
        </>
      }
      overlays={
        <OperatorDrawer
          open={drawer.open}
          operator={drawer.operator}
          region={region}
          canEdit={drawer.operator ? canEdit : canCreate}
          onCreated={(operator) => setDrawer({ open: true, operator })}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      <DataTable<Operator>
        label={t("shell:page.operators")}
        query={operators}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(operator) => setDrawer({ open: true, operator })}
      />
    </ListPage>
  );
}

export function OperatorsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Operators key={region.id} region={region} />;
}
