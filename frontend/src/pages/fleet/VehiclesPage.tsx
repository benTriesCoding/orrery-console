// Fleet > Vehicles (FR-FLEET-01..06): the region's vehicles with filters (operator, search
// by name or plate), status tabs, a sortable paged table, Excel export, and a drawer to
// register, view and edit a vehicle and change its status.
//
// What a user can do follows their permissions (requirements 8.1): fleet.export shows Export,
// fleet.create shows Register, fleet.edit makes the drawer editable; the provider must also
// allow writing vehicles (capabilities.write_vehicles).
import { PlusOutlined } from "@ant-design/icons";
import { Button } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useMetaConfig, useOperators, useVehicles } from "../../api/queries";
import type { Region, Vehicle, VehicleListQuery } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import {
  EMPTY_VALUE,
  formatContextFor,
  formatDateTime,
  formatFuelEfficiency,
  formatNumber,
} from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { VehicleDrawer } from "./VehicleDrawer";
import { VEHICLE_STATUSES } from "./vehicleForm";
import { VehicleStatusChip } from "./VehicleStatusChip";

const LIST_OPTIONS: ListOptions = { filterKeys: ["operator_id", "status"] };

/** The drawer and what it shows: a vehicle, or null for a new one (kept while it closes). */
interface DrawerState {
  open: boolean;
  vehicle: Vehicle | null;
}

function Vehicles({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as VehicleListQuery;
  const vehicles = useVehicles(region.id, query);
  const operators = useOperators(region.id);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, vehicle: null });

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const writable = meta.data?.provider.capabilities.write_vehicles ?? false;
  const canCreate = writable && can("fleet.create");
  const canEdit = writable && can("fleet.edit");

  const operatorList = operators.data?.items ?? [];
  const operatorName = (id: string) =>
    operatorList.find((operator) => operator.id === id)?.name ?? EMPTY_VALUE;
  const statusOptions = VEHICLE_STATUSES.map((status) => ({
    value: status,
    label: t(`fleet:status.${status}`),
  }));

  const columns: ColumnsType<Vehicle> = [
    {
      key: "display_name",
      title: t("fleet:vehicle.field.displayName"),
      dataIndex: "display_name",
      sorter: true,
    },
    {
      key: "operator",
      title: t("fleet:vehicle.field.operator"),
      render: (_value, vehicle) => operatorName(vehicle.operator_id),
    },
    {
      key: "plate_number",
      title: t("fleet:vehicle.field.plateNumber"),
      dataIndex: "plate_number",
      sorter: true,
    },
    { key: "model", title: t("fleet:vehicle.field.model"), dataIndex: "model" },
    {
      key: "model_year",
      title: t("fleet:vehicle.field.modelYear"),
      dataIndex: "model_year",
      align: "right",
      sorter: true,
    },
    {
      key: "capacity",
      title: t("fleet:vehicle.field.capacity"),
      align: "right",
      sorter: true,
      render: (_value, vehicle) => formatNumber(vehicle.capacity, ctx),
    },
    {
      key: "fuel_type",
      title: t("fleet:vehicle.field.fuelType"),
      render: (_value, vehicle) => t(`fleet:fuel.${vehicle.fuel_type}`),
    },
    {
      key: "fuel_efficiency",
      title: t("fleet:vehicle.field.fuelEfficiency"),
      align: "right",
      render: (_value, vehicle) =>
        formatFuelEfficiency(vehicle.fuel_efficiency, vehicle.fuel_efficiency_unit, ctx),
    },
    {
      key: "status",
      title: t("fleet:vehicle.field.status"),
      sorter: true,
      render: (_value, vehicle) => <VehicleStatusChip status={vehicle.status} />,
    },
    {
      key: "registered_at",
      title: t("fleet:vehicle.field.registeredAt"),
      sorter: true,
      render: (_value, vehicle) => formatDateTime(vehicle.registered_at, ctx, { style: "date" }),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/vehicles/export", {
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
              label: t("fleet:vehicle.field.operator"),
              options: operatorList.map((operator) => ({
                value: operator.id,
                label: operator.name,
              })),
              width: 200,
            },
          ]}
          searchFields={[
            { value: "display_name", label: t("fleet:vehicle.field.displayName") },
            { value: "plate_number", label: t("fleet:vehicle.field.plateNumber") },
          ]}
        />
      }
      tabs={
        <StatusTabs
          label={t("fleet:vehicle.field.status")}
          value={list.state.filters.status}
          options={statusOptions}
          onChange={(status) =>
            list.search({ ...list.state, filters: { ...list.state.filters, status } })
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
              onClick={() => setDrawer({ open: true, vehicle: null })}
            >
              {t("list:toolbar.register")}
            </Button>
          )}
        </>
      }
      overlays={
        <VehicleDrawer
          open={drawer.open}
          vehicle={drawer.vehicle}
          region={region}
          operators={operatorList}
          canEdit={drawer.vehicle ? canEdit : canCreate}
          showTrips={can("operations.view")}
          onChanged={(vehicle) => setDrawer({ open: true, vehicle })}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      <DataTable<Vehicle>
        label={t("shell:page.vehicles")}
        query={vehicles}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(vehicle) => setDrawer({ open: true, vehicle })}
      />
    </ListPage>
  );
}

export function VehiclesPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Vehicles key={region.id} region={region} />;
}
