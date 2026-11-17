// Fleet > Drivers (FR-FLEET-10..12): the region's drivers with filters (operator, search by
// name), status tabs (Active / Inactive), a sortable paged table, Excel export, and a drawer
// to register, view and edit a driver and activate or deactivate them.
//
// What a user can do follows their permissions (requirements 8.1) and the provider's capability
// write_drivers: fleet.export shows Export, fleet.create shows Register, fleet.edit makes the
// drawer editable. Operator accounts see and manage only their own drivers (the server
// scopes the data). Mobile numbers are masked without pii.reveal (the server masks them).
import { PlusOutlined } from "@ant-design/icons";
import { Button } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useDrivers, useMetaConfig, useOperators, useVehicles } from "../../api/queries";
import type { Driver, DriverListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime, formatPhone } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { DriverDrawer, DriverStatusChip } from "./DriverDrawer";
import { DRIVER_STATUSES } from "./driverForm";

const LIST_OPTIONS: ListOptions = { filterKeys: ["operator_id", "is_active"] };
/** Enough for every vehicle of a region (the API's largest page), for names and the form. */
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;

/** The drawer and what it shows: a driver, or null for a new one (kept while it closes). */
interface DrawerState {
  open: boolean;
  driver: Driver | null;
}

function Drivers({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as DriverListQuery;
  const drivers = useDrivers(region.id, query);
  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, driver: null });

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const writable = meta.data?.provider.capabilities.write_drivers ?? false;
  const canCreate = writable && can("fleet.create");
  const canEdit = writable && can("fleet.edit");

  const operatorList = operators.data?.items ?? [];
  const vehicleList = vehicles.data?.items ?? [];
  const operatorName = (id: string) =>
    operatorList.find((operator) => operator.id === id)?.name ?? EMPTY_VALUE;
  const vehicleName = (id: string | null | undefined) =>
    vehicleList.find((vehicle) => vehicle.id === id)?.display_name ?? EMPTY_VALUE;

  const columns: ColumnsType<Driver> = [
    { key: "name", title: t("fleet:driver.field.name"), dataIndex: "name", sorter: true },
    {
      key: "operator",
      title: t("fleet:driver.field.operator"),
      render: (_value, driver) => operatorName(driver.operator_id),
    },
    {
      key: "phone",
      title: t("fleet:driver.field.mobile"),
      render: (_value, driver) => formatPhone(driver.phone, ctx),
    },
    {
      key: "default_vehicle",
      title: t("fleet:driver.field.defaultVehicle"),
      render: (_value, driver) => vehicleName(driver.default_vehicle_id),
    },
    {
      key: "status",
      title: t("fleet:driver.field.status"),
      render: (_value, driver) => <DriverStatusChip active={driver.is_active} />,
    },
    {
      key: "registered_at",
      title: t("fleet:driver.field.registeredAt"),
      sorter: true,
      render: (_value, driver) => formatDateTime(driver.registered_at, ctx, { style: "date" }),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/drivers/export", {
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
          selects={[
            {
              name: "operator_id",
              label: t("fleet:driver.field.operator"),
              options: operatorList.map((operator) => ({
                value: operator.id,
                label: operator.name,
              })),
              width: 200,
            },
          ]}
          searchFields={[{ value: "name", label: t("fleet:driver.field.name") }]}
        />
      }
      tabs={
        <StatusTabs
          label={t("fleet:driver.field.status")}
          value={list.state.filters.is_active}
          options={DRIVER_STATUSES.map((value) => ({
            value,
            label: t(`fleet:driver.status.${value === "true" ? "active" : "inactive"}`),
          }))}
          onChange={(is_active) =>
            list.search({ ...list.state, filters: { ...list.state.filters, is_active } })
          }
        />
      }
      actions={
        <>
          {can("fleet.export") && <ExportButton onExport={exportList} />}
          {canCreate && (
            <Button
              type="primary"
              icon={<PlusOutlined />}
              loading={operators.isPending}
              onClick={() => setDrawer({ open: true, driver: null })}
            >
              {t("list:toolbar.register")}
            </Button>
          )}
        </>
      }
      overlays={
        <DriverDrawer
          open={drawer.open}
          driver={drawer.driver}
          region={region}
          operators={operatorList}
          vehicles={vehicleList}
          canEdit={drawer.driver ? canEdit : canCreate}
          onChanged={(driver) => setDrawer({ open: true, driver })}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      <DataTable<Driver>
        label={t("shell:page.drivers")}
        query={drivers}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(driver) => setDrawer({ open: true, driver })}
      />
    </ListPage>
  );
}

export function DriversPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Drivers key={region.id} region={region} />;
}
