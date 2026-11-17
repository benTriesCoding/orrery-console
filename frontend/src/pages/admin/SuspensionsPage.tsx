// Administration > Service suspensions (FR-ADM-02): planned pauses of service. Status tabs
// All / Planned / Active / Ended (by the region's today); filters inactive type and scope
// type and a search in the title; columns No., title, scope type (with what it pauses),
// inactive type, date period, time window, weekdays, registered. Register (administration
// .create) and a row (edit with administration.edit; ended ones and other users read-only)
// open SuspensionDrawer. Suspensions in effect are greyed on the live dashboard (FR-ADM-03).
import { PlusOutlined } from "@ant-design/icons";
import { Button, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import {
  useAllStops,
  useMetaConfig,
  useServiceAreas,
  useSuspensions,
  useVehicles,
} from "../../api/queries";
import type { Region, ServiceSuspension, SuspensionListQuery } from "../../api/types";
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
import { SuspensionDrawer } from "./SuspensionDrawer";
import {
  INACTIVE_TYPES,
  periodText,
  SCOPE_TYPES,
  STATUS_TONES,
  STATUSES,
  type TargetNames,
  targetText,
  timeText,
  weekdaysText,
} from "./suspensionForm";

const LIST_OPTIONS: ListOptions = { filterKeys: ["status", "inactive_type", "scope_type"] };
const ALL_VEHICLES = { page_size: 100, sort: "display_name:asc" } as const;

interface DrawerState {
  open: boolean;
  suspension: ServiceSuspension | null;
}

/** Names of the region's service areas, stops and vehicles, to show and choose targets. */
function useTargetNames(region: Region, locale: string): TargetNames {
  const areas = useServiceAreas(region.id).data;
  const stops = useAllStops(region.id).data;
  const vehicles = useVehicles(region.id, ALL_VEHICLES).data?.items;
  return useMemo(
    () => ({
      service_area: new Map(
        (areas ?? []).map((area) => [
          area.id,
          localizedText(area.name, locale, region.default_locale),
        ]),
      ),
      stop: new Map(
        (stops ?? []).map((stop) => [
          stop.id,
          `${stop.code} ${localizedText(stop.name, locale, region.default_locale)}`,
        ]),
      ),
      vehicle: new Map((vehicles ?? []).map((vehicle) => [vehicle.id, vehicle.display_name])),
    }),
    [areas, stops, vehicles, locale, region.default_locale],
  );
}

function Suspensions({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as SuspensionListQuery;
  const suspensions = useSuspensions(region.id, query);
  const names = useTargetNames(region, i18n.language);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, suspension: null });
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const writable = meta.data?.provider.capabilities.write_suspensions ?? false;
  const can = (permission: string) => writable && user.permissions.includes(permission);

  const columns: ColumnsType<ServiceSuspension> = [
    {
      key: "title",
      title: t("admin:suspensions.field.title"),
      render: (_value, suspension) => (
        <div style={{ minWidth: 140 }}>
          <div>{suspension.title}</div>
          <StatusChip tone={STATUS_TONES[suspension.status]}>
            {t(`admin:suspensions.status.${suspension.status}`)}
          </StatusChip>
        </div>
      ),
    },
    {
      key: "scope_type",
      title: t("admin:suspensions.field.scopeType"),
      render: (_value, suspension) => (
        <div style={{ minWidth: 120 }}>
          <div>{t(`admin:suspensions.scope.${suspension.scope_type}`)}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {targetText(suspension, names, t)}
          </Typography.Text>
        </div>
      ),
    },
    {
      key: "inactive_type",
      title: t("admin:suspensions.field.inactiveType"),
      render: (_value, suspension) => t(`admin:suspensions.inactive.${suspension.inactive_type}`),
    },
    {
      key: "date_from",
      title: t("admin:suspensions.field.period"),
      sorter: true,
      render: (_value, suspension) => periodText(suspension, ctx),
    },
    {
      key: "time",
      title: t("admin:suspensions.field.time"),
      render: (_value, suspension) => timeText(suspension, t),
    },
    {
      key: "weekdays",
      title: t("admin:suspensions.field.weekdays"),
      render: (_value, suspension) => weekdaysText(suspension.weekdays, t),
    },
    {
      key: "created_at",
      title: t("admin:suspensions.field.registered"),
      sorter: true,
      render: (_value, suspension) => (
        <div>
          <div>{formatDateTime(suspension.created_at, ctx)}</div>
          <Typography.Text type="secondary" style={{ fontSize: 12 }}>
            {suspension.created_by_name ?? EMPTY_VALUE}
          </Typography.Text>
        </div>
      ),
    },
  ];

  const open = drawer.suspension;
  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={list.reset}
          selects={[
            {
              name: "inactive_type",
              label: t("admin:suspensions.field.inactiveType"),
              options: INACTIVE_TYPES.map((value) => ({
                value,
                label: t(`admin:suspensions.inactive.${value}`),
              })),
            },
            {
              name: "scope_type",
              label: t("admin:suspensions.field.scopeType"),
              options: SCOPE_TYPES.map((value) => ({
                value,
                label: t(`admin:suspensions.scope.${value}`),
              })),
            },
          ]}
          searchFields={[{ value: "title", label: t("admin:suspensions.field.title") }]}
        />
      }
      tabs={
        <StatusTabs
          label={t("admin:suspensions.field.status")}
          value={list.state.filters.status}
          options={STATUSES.map((value) => ({
            value,
            label: t(`admin:suspensions.status.${value}`),
          }))}
          onChange={(value) =>
            list.search({ ...list.state, filters: { ...list.state.filters, status: value } })
          }
        />
      }
      actions={
        can("administration.create") && (
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setDrawer({ open: true, suspension: null })}
          >
            {t("admin:suspensions.register")}
          </Button>
        )
      }
      overlays={
        <SuspensionDrawer
          open={drawer.open}
          suspension={open}
          region={region}
          canWrite={open ? can("administration.edit") : can("administration.create")}
          names={names}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      <DataTable<ServiceSuspension>
        label={t("shell:page.serviceSuspensions")}
        query={suspensions}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(suspension) => setDrawer({ open: true, suspension })}
      />
    </ListPage>
  );
}

export function SuspensionsPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Suspensions key={region.id} region={region} />;
}
