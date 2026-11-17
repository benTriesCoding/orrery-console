// Customer center > Inquiries (FR-CS-04): riders' questions with filters (type, period,
// search by title or passenger ID), the tabs Waiting for an answer / Answered, a paged table
// (No., received, passenger ID, type, question, status), Excel export
// (customer_center.export) and a drawer with the message and the answer editor
// (customer_center.edit and the provider's write_inquiries).
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";
import { Link } from "react-router";

import { api } from "../../api/client";
import { downloadFile } from "../../api/download";
import { useInquiries, useMetaConfig } from "../../api/queries";
import type { Inquiry, InquiryListQuery, Region } from "../../api/types";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { ExportButton } from "../../components/list/ExportButton";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { StatusTabs } from "../../components/list/StatusTabs";
import { useListState } from "../../components/list/useListState";
import { EmptyState } from "../../components/states/EmptyState";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { useRegion } from "../../region/regionContext";
import { passengerLink } from "../passengers/links";
import { INQUIRY_STATUSES, INQUIRY_TYPES } from "./callText";
import { InquiryDrawer } from "./InquiryDrawer";
import { InquiryStatusChip } from "./InquiryStatusChip";

const LIST_OPTIONS: ListOptions = { filterKeys: ["type", "status"] };

interface DrawerState {
  open: boolean;
  inquiry: Inquiry | null;
}

function Inquiries({ region }: { region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as InquiryListQuery;
  const inquiries = useInquiries(region.id, query);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, inquiry: null });
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const writable = meta.data?.provider.capabilities.write_inquiries ?? false;

  const columns: ColumnsType<Inquiry> = [
    {
      key: "created_at",
      title: t("support:inquiry.field.receivedAt"),
      sorter: true,
      render: (_value, inquiry) => formatDateTime(inquiry.created_at, ctx),
    },
    {
      key: "passenger",
      title: t("support:inquiry.field.passengerId"),
      render: (_value, inquiry) =>
        inquiry.passenger_public_id && can("passengers.view") ? (
          <Link
            to={passengerLink(inquiry.passenger_public_id)}
            onClick={(event) => event.stopPropagation()}
          >
            {inquiry.passenger_public_id}
          </Link>
        ) : (
          (inquiry.passenger_public_id ?? EMPTY_VALUE)
        ),
    },
    {
      key: "type",
      title: t("support:inquiry.field.type"),
      render: (_value, inquiry) => t(`support:inquiry.type.${inquiry.type}`),
    },
    { key: "title", title: t("support:inquiry.field.title"), dataIndex: "title" },
    {
      key: "status",
      title: t("support:inquiry.field.status"),
      render: (_value, inquiry) => <InquiryStatusChip status={inquiry.status ?? "pending"} />,
    },
  ];

  const exportList = () =>
    downloadFile(
      api.GET("/api/v1/inquiries/export", {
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
              name: "type",
              label: t("support:inquiry.field.type"),
              options: INQUIRY_TYPES.map((value) => ({
                value,
                label: t(`support:inquiry.type.${value}`),
              })),
              width: 170,
            },
          ]}
          searchFields={[
            { value: "title", label: t("support:inquiry.search.title") },
            { value: "passenger", label: t("support:inquiry.search.passenger") },
          ]}
        />
      }
      tabs={
        <StatusTabs
          label={t("support:inquiry.field.status")}
          value={list.state.filters.status}
          options={INQUIRY_STATUSES.map((value) => ({
            value,
            label: t(`support:inquiry.status.${value}`),
          }))}
          onChange={(status) =>
            list.search({ ...list.state, filters: { ...list.state.filters, status } })
          }
        />
      }
      actions={can("customer_center.export") && <ExportButton onExport={exportList} />}
      overlays={
        <InquiryDrawer
          open={drawer.open}
          inquiry={drawer.inquiry}
          region={region}
          canAnswer={writable && can("customer_center.edit")}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
        />
      }
    >
      <DataTable<Inquiry>
        label={t("shell:page.inquiries")}
        query={inquiries}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(inquiry) => setDrawer({ open: true, inquiry })}
      />
    </ListPage>
  );
}

export function InquiriesPage() {
  const { t } = useT();
  const { region } = useRegion();
  if (!region) {
    return <EmptyState description={t("shell:header.noRegion")} />;
  }
  return <Inquiries key={region.id} region={region} />;
}
