// Customer center > Calls (dispatch registration) (FR-CS-01..03): the region's calls with
// filters (period, today by default; operator; vehicle; booking type; channel; search by
// passenger ID, nickname, phone or vehicle), the tabs In progress / Reserved / Completed,
// a paged table with the FR-CS-01 columns (with the pickup window offered to the rider under
// the pickup and drop-off times, D-194), Excel export (customer_center.export), and
// "Register call" (customer_center.create and the provider's write_calls). Selecting a row
// opens the call, where it can be cancelled (customer_center.edit).
//
// The In progress tab reloads every 30 seconds, and Refresh reloads at once: the simulation
// moves calls along between two looks at the list (D-126).
import { PlusOutlined, ReloadOutlined } from "@ant-design/icons";
import { Button, Flex, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useAllStops, useCalls, useMetaConfig, useOperators, useVehicles } from "../../api/queries";
import type { Call, CallListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { todayRange } from "../../components/list/datePresets";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime, toRegionTime } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { passengerLink } from "../passengers/links";
import { CallDrawer } from "./CallDrawer";
import { CallStatusChip } from "./CallStatusChip";
import { CALL_STAGES, pickupWindow } from "./callText";
import { RegisterCallDrawer } from "./RegisterCallDrawer";
import { stopLabel } from "./stops";

const FILTER_KEYS = ["stage", "booking_type", "channel", "operator_id", "vehicle_id"];
/** Enough for every vehicle of a region in the vehicle filter (the API's largest page). */
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;

interface DrawerState {
  open: boolean;
  call: Call | null;
}

function Calls({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const options = useMemo<ListOptions>(
    () => ({ filterKeys: FILTER_KEYS, defaultDates: () => todayRange(region.timezone) }),
    [region.timezone],
  );
  const list = useListState(options);
  const [params] = useSearchParams();
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as CallListQuery;
  const calls = useCalls(region.id, query, list.state.filters.stage === "in_progress");
  const operators = useOperators(region.id);
  const vehicles = useVehicles(region.id, ALL_VEHICLES);
  const stops = useAllStops(region.id);
  const [details, setDetails] = useState<DrawerState>({ open: false, call: null });
  const [registering, setRegistering] = useState(false);

  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const writable = meta.data?.provider.capabilities.write_calls ?? false;
  const stop = (id: string) => stopLabel(stops.data, id, i18n.language, region.default_locale);
  const clock = (value: string | null | undefined) =>
    value ? toRegionTime(value, region.timezone) : EMPTY_VALUE;

  const operatorId = list.state.filters.operator_id;
  const vehicleOptions = (vehicles.data?.items ?? [])
    .filter((vehicle) => !operatorId || vehicle.operator_id === operatorId)
    .map((vehicle) => ({ value: vehicle.id, label: vehicle.display_name }));

  const columns: ColumnsType<Call> = [
    {
      key: "requested_at",
      title: t("support:call.field.requestedAt"),
      sorter: true,
      render: (_value, call) => formatDateTime(call.requested_at, ctx),
    },
    {
      key: "booking_type",
      title: t("support:call.field.bookingType"),
      render: (_value, call) => (
        <Flex vertical>
          {t(`support:call.bookingType.${call.booking_type}`)}
          {call.reserved_for && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {formatDateTime(call.reserved_for, ctx)}
            </Typography.Text>
          )}
        </Flex>
      ),
    },
    {
      key: "nickname",
      title: t("support:call.field.nickname"),
      render: (_value, call) => call.passenger_nickname ?? EMPTY_VALUE,
    },
    {
      key: "passenger",
      title: t("support:call.field.passengerId"),
      render: (_value, call) =>
        call.passenger_public_id && can("passengers.view") ? (
          <Link
            to={passengerLink(call.passenger_public_id)}
            onClick={(event) => event.stopPropagation()}
          >
            {call.passenger_public_id}
          </Link>
        ) : (
          (call.passenger_public_id ?? EMPTY_VALUE)
        ),
    },
    {
      key: "phone_last4",
      title: t("support:call.field.phoneLast4"),
      render: (_value, call) => call.passenger_phone_last4 ?? EMPTY_VALUE,
    },
    {
      key: "status",
      title: t("support:call.field.status"),
      render: (_value, call) => <CallStatusChip status={call.status} />,
    },
    {
      key: "vehicle_plate",
      title: t("support:call.field.vehiclePlate"),
      render: (_value, call) => call.vehicle_plate ?? EMPTY_VALUE,
    },
    {
      key: "vehicle_name",
      title: t("support:call.field.vehicleName"),
      render: (_value, call) => call.vehicle_name ?? EMPTY_VALUE,
    },
    {
      key: "pickup",
      title: t("support:call.field.pickupStop"),
      render: (_value, call) => stop(call.pickup_stop_id),
    },
    {
      key: "dropoff",
      title: t("support:call.field.dropoffStop"),
      render: (_value, call) => stop(call.dropoff_stop_id),
    },
    {
      key: "times",
      title: t("support:call.field.pickupDropoff"),
      render: (_value, call) => {
        const window = pickupWindow(call, region.timezone);
        return (
          <Flex vertical>
            {`${clock(call.picked_up_at)} / ${clock(call.dropped_off_at)}`}
            {window && (
              <Typography.Text type="secondary" style={{ fontSize: 12 }}>
                {t("support:call.windowShort", window)}
              </Typography.Text>
            )}
          </Flex>
        );
      },
    },
    {
      key: "channel",
      title: t("support:call.field.channel"),
      render: (_value, call) => t(`support:call.channel.${call.channel}`),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/calls/export", {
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
          period={{ timeZone: region.timezone }}
          selects={[
            {
              name: "operator_id",
              label: t("support:call.field.operator"),
              options: (operators.data?.items ?? []).map((operator) => ({
                value: operator.id,
                label: operator.name,
              })),
              width: 180,
            },
            {
              name: "vehicle_id",
              label: t("support:call.field.vehicle"),
              options: vehicleOptions,
              width: 120,
            },
            {
              name: "booking_type",
              label: t("support:call.field.bookingType"),
              options: (["on_demand", "reservation"] as const).map((value) => ({
                value,
                label: t(`support:call.bookingType.${value}`),
              })),
              width: 130,
            },
            {
              name: "channel",
              label: t("support:call.field.channel"),
              options: (["app", "phone", "staff"] as const).map((value) => ({
                value,
                label: t(`support:call.channel.${value}`),
              })),
              width: 110,
            },
          ]}
          searchFields={[
            { value: "passenger", label: t("support:call.search.passenger") },
            { value: "nickname", label: t("support:call.search.nickname") },
            { value: "phone", label: t("support:call.search.phone") },
            { value: "vehicle", label: t("support:call.search.vehicle") },
          ]}
        />
      }
      tabs={
        <StatusTabs
          label={t("support:call.field.status")}
          value={list.state.filters.stage}
          options={CALL_STAGES.map((value) => ({
            value,
            label: t(`support:call.stage.${value}`),
          }))}
          onChange={(stage) =>
            list.search({
              ...list.state,
              // The default period (today) stays computed, not written into the URL (D-090).
              dateFrom: params.has("date_from") ? list.state.dateFrom : undefined,
              dateTo: params.has("date_to") ? list.state.dateTo : undefined,
              filters: { ...list.state.filters, stage },
            })
          }
        />
      }
      actions={
        <>
          <Button
            icon={<ReloadOutlined />}
            loading={calls.isFetching}
            onClick={() => void calls.refetch()}
          >
            {t("support:call.refresh")}
          </Button>
          {can("customer_center.export") && <ExportButton onExport={exportList} />}
          {writable && can("customer_center.create") && (
            <Button type="primary" icon={<PlusOutlined />} onClick={() => setRegistering(true)}>
              {t("support:call.register")}
            </Button>
          )}
        </>
      }
      overlays={
        <>
          <RegisterCallDrawer
            open={registering}
            region={region}
            onClose={() => setRegistering(false)}
          />
          <CallDrawer
            open={details.open}
            call={details.call}
            region={region}
            canCancel={writable && can("customer_center.edit")}
            onChanged={(call) => setDetails({ open: true, call })}
            onClose={() => setDetails((current) => ({ ...current, open: false }))}
          />
        </>
      }
    >
      <DataTable<Call>
        label={t("shell:page.calls")}
        query={calls}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(call) => setDetails({ open: true, call })}
      />
    </ListPage>
  );
}

export function CallsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Calls key={region.id} region={region} />;
}
