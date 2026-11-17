// Publish for an ordered kind of app content (FR-APP-01): when it was last published and by
// whom, whether the ON items changed since, and the Publish button (app_content.edit and the
// provider's publish_content), which asks first and then sends every ON item in order.
import { CloudUploadOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Flex, Typography } from "antd";

import { type OrderedKind, useOrderedContentWrites, usePublication } from "../../api/queries";
import type { Region } from "../../api/types";
import { errorText } from "../../components/list/fieldErrors";
import { StatusChip } from "../../components/list/StatusChip";
import { formatContextFor, formatDateTime } from "../../format";
import { useT } from "../../i18n/useT";

interface PublishBarProps {
  kind: OrderedKind;
  region: Region;
  canPublish: boolean;
}

export function PublishBar({ kind, region, canPublish }: PublishBarProps) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const state = usePublication(kind, region.id);
  const writes = useOrderedContentWrites(kind, region.id);
  const ctx = formatContextFor(region, i18n.language);
  const data = state.data;

  const publish = () => {
    const count = data?.item_count ?? 0;
    modal.confirm({
      title: t("content:publish.confirmTitle", { count }),
      content: t("content:publish.confirmText", { count }),
      okText: t("content:publish.button"),
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          await writes.publish.mutateAsync();
          void message.success(t("content:publish.done", { count }));
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  return (
    <Flex gap={12} align="center" wrap>
      <Typography.Text type="secondary" aria-live="polite">
        {data?.last
          ? t("content:publish.last", {
              when: formatDateTime(data.last.published_at, ctx),
              who: data.last.published_by_name ?? "-",
              count: data.last.item_count,
            })
          : t("content:publish.never")}
      </Typography.Text>
      {data?.changed && <StatusChip tone="caution">{t("content:publish.changed")}</StatusChip>}
      {canPublish && (
        <Button
          icon={<CloudUploadOutlined />}
          type={data?.changed ? "primary" : "default"}
          loading={writes.publish.isPending}
          disabled={!data}
          onClick={publish}
        >
          {t("content:publish.button")}
        </Button>
      )}
    </Flex>
  );
}
