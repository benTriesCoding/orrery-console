// Passengers (FR-PAX-01..03): the region's riders with filters (sign-up type, minor, sign-up
// period, search by passenger ID, nickname, phone or email), a sortable paged table, Excel
// export (passengers.export) and a drawer with the passenger's details and calls.
//
// Email and phone are always masked, also for administrators: the drawer's "Show contact
// details" (pii.reveal) shows one passenger's in full and the server audits it (D-122).
// Other pages open a passenger with passengerLink() (links.ts): the list searched by the
// public ID, with that passenger's drawer open.
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { usePassengers } from "../../api/queries";
import type { Passenger, PassengerListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import { type ListOptions, withParams } from "../../components/list/listState";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime, formatPhone } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { OPEN_PARAM } from "./links";
import { PassengerDrawer } from "./PassengerDrawer";
import { SIGNUP_TYPES } from "./passengerText";

const LIST_OPTIONS: ListOptions = { filterKeys: ["signup_type", "is_minor"] };

interface DrawerState {
  open: boolean;
  passenger: Passenger | null;
}

function Passengers({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as PassengerListQuery;
  const passengers = usePassengers(region.id, query);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, passenger: null });
  const [params, setParams] = useSearchParams();
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  // A link from another page (?open=<public ID>): that passenger's drawer is open while the
  // parameter is in the URL and the list has found them; closing it removes the parameter.
  const openId = params.get(OPEN_PARAM);
  const linked = openId ? passengers.data?.items.find((item) => item.public_id === openId) : null;
  const shown: DrawerState = linked ? { open: true, passenger: linked } : drawer;
  const close = () => {
    if (linked) {
      setParams((current) => withParams(current, { [OPEN_PARAM]: undefined }), { replace: true });
    }
    setDrawer({ open: false, passenger: shown.passenger });
  };

  const columns: ColumnsType<Passenger> = [
    {
      key: "signed_up_at",
      title: t("passengers:field.signedUpAt"),
      sorter: true,
      render: (_value, passenger) => formatDateTime(passenger.signed_up_at, ctx),
    },
    {
      key: "public_id",
      title: t("passengers:field.publicId"),
      dataIndex: "public_id",
      sorter: true,
    },
    { key: "nickname", title: t("passengers:field.nickname"), dataIndex: "nickname", sorter: true },
    {
      key: "minor",
      title: t("passengers:field.minor"),
      align: "center",
      render: (_value, passenger) =>
        t(passenger.is_minor ? "passengers:minor.yes" : "passengers:minor.no"),
    },
    {
      key: "signup_type",
      title: t("passengers:field.signupType"),
      render: (_value, passenger) => t(`passengers:signupType.${passenger.signup_type}`),
    },
    {
      key: "email",
      title: t("passengers:field.email"),
      render: (_value, passenger) => passenger.email ?? EMPTY_VALUE,
    },
    {
      key: "phone",
      title: t("passengers:field.phone"),
      render: (_value, passenger) => formatPhone(passenger.phone, ctx),
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/passengers/export", {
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
              name: "signup_type",
              label: t("passengers:field.signupType"),
              options: SIGNUP_TYPES.map((value) => ({
                value,
                label: t(`passengers:signupType.${value}`),
              })),
              width: 190,
            },
            {
              name: "is_minor",
              label: t("passengers:field.minor"),
              options: [
                { value: "true", label: t("passengers:minor.yes") },
                { value: "false", label: t("passengers:minor.no") },
              ],
              width: 100,
            },
          ]}
          searchFields={[
            { value: "public_id", label: t("passengers:field.publicId") },
            { value: "nickname", label: t("passengers:field.nickname") },
            { value: "phone", label: t("passengers:field.phone") },
            { value: "email", label: t("passengers:field.email") },
          ]}
        />
      }
      actions={
        user.permissions.includes("passengers.export") && <ExportButton onExport={exportList} />
      }
      overlays={
        <PassengerDrawer
          open={shown.open}
          passenger={shown.passenger}
          region={region}
          onClose={close}
        />
      }
    >
      <DataTable<Passenger>
        label={t("shell:page.passengers")}
        query={passengers}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(passenger) => setDrawer({ open: true, passenger })}
      />
    </ListPage>
  );
}

export function PassengersPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Passengers key={region.id} region={region} />;
}
