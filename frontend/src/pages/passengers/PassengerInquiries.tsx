// A passenger's inquiries (FR-PAX-03): newest first, 10 per page, with type, question and
// status. The full message and the answer are on the Inquiries page.
import { Table } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { usePassengerInquiries } from "../../api/queries";
import type { Inquiry, Region } from "../../api/types";
import { ErrorState } from "../../components/states/ErrorState";
import { formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";
import { InquiryStatusChip } from "../support/InquiryStatusChip";

export function PassengerInquiries({
  region,
  passengerId,
}: {
  region: Region;
  passengerId: string;
}) {
  const { t, i18n } = useT();
  const [page, setPage] = useState(1);
  const inquiries = usePassengerInquiries(region.id, passengerId, page);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  if (inquiries.isError) {
    return <ErrorState error={inquiries.error} onRetry={() => void inquiries.refetch()} />;
  }
  const columns: ColumnsType<Inquiry> = [
    {
      key: "created_at",
      title: t("support:inquiry.field.receivedAt"),
      render: (_value, inquiry) => formatDateTime(inquiry.created_at, ctx),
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
  return (
    <Table<Inquiry>
      aria-label={t("passengers:inquiries.title")}
      rowKey="id"
      size="small"
      columns={columns}
      dataSource={inquiries.data?.items ?? []}
      loading={inquiries.isFetching}
      locale={{ emptyText: t("passengers:inquiries.empty") }}
      scroll={{ x: "max-content" }}
      pagination={{
        current: page,
        pageSize: 10,
        total: inquiries.data?.total ?? 0,
        showSizeChanger: false,
        hideOnSinglePage: true,
        onChange: setPage,
      }}
    />
  );
}
