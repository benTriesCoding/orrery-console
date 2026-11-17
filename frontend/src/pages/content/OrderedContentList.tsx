// The list of one kind of ordered app content (FR-APP-01/02, FR-LIST-09): top banners, spot
// bubbles or popups, in the rider app's order, with filters (language, status, title search),
// what the app shows now, the publish window, ▲/▼ to change the order within a language,
// Publish, Register and the drawer, and row checkboxes with bulk ON, OFF and Delete
// (FR-APP-01 "select", FR-LIST-08). Used by the Home content page (one tab per kind) and the
// Popups page. No export (requirements 8.1).
import { ArrowDownOutlined, ArrowUpOutlined, PlusOutlined } from "@ant-design/icons";
import { App as AntApp, Button, Flex, Typography } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import {
  orderedImageUrl,
  useMetaConfig,
  useOrderedContent,
  useOrderedContentWrites,
} from "../../api/queries";
import type { ContentItem, OrderedListQuery, Region } from "../../api/types";
import { useAppConfig } from "../../app/appConfig";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { errorText } from "../../components/list/fieldErrors";
import { FilterBar } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useCheckedRows } from "../../components/list/useCheckedRows";
import { useListState } from "../../components/list/useListState";
import { EMPTY_VALUE, type FormatContext, formatContextFor, formatDateTime } from "../../format";
import { isSupportedLocale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import { CONTENT_STATUSES } from "./articleForm";
import { ContentBulkBar } from "./ContentBulkBar";
import { OrderedContentDrawer } from "./OrderedContentDrawer";
import { type OrderedKindConfig, showsImage } from "./orderedContent";
import { orderedPreview } from "./preview";
import { PreviewButton } from "./PreviewButton";
import { PublishBar } from "./PublishBar";
import { VisibilityChip } from "./VisibilityChip";

const LIST_OPTIONS: ListOptions = { filterKeys: ["locale", "status"] };

interface DrawerState {
  open: boolean;
  item: ContentItem | null;
}

function WindowCell({ item, ctx }: { item: ContentItem; ctx: FormatContext }) {
  if (!item.publish_from && !item.publish_to) {
    return <>{EMPTY_VALUE}</>;
  }
  return (
    <Flex vertical style={{ fontSize: 12, lineHeight: 1.5 }}>
      <span>{item.publish_from ? formatDateTime(item.publish_from, ctx) : EMPTY_VALUE} ~</span>
      <span>{item.publish_to ? formatDateTime(item.publish_to, ctx) : EMPTY_VALUE}</span>
    </Flex>
  );
}

interface OrderedContentListProps {
  config: OrderedKindConfig;
  region: Region;
  /** Reset the filters (the Home content page keeps its tab). */
  onReset: () => void;
}

export function OrderedContentList({ config, region, onReset }: OrderedContentListProps) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const meta = useMetaConfig();
  const { locales } = useAppConfig();
  const { message } = AntApp.useApp();
  const list = useListState(LIST_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as OrderedListQuery;
  const items = useOrderedContent(config.kind, region.id, query);
  const writes = useOrderedContentWrites(config.kind, region.id);
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, item: null });
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const checked = useCheckedRows(JSON.stringify([config.kind, query]), items.data?.items ?? []);
  const bulk = can("app_content.edit") || can("app_content.delete");
  const languageName = (code: string) =>
    isSupportedLocale(code) ? t(`shell:language.${code}`) : code;
  // The order is kept per language, so ▲/▼ appear once a language is chosen and the list is
  // in the rider app's order.
  const reorderable =
    can("app_content.edit") && Boolean(list.state.filters.locale) && !list.state.sort;
  const total = items.data?.total ?? 0;
  const firstIndex = (list.state.page - 1) * list.state.pageSize;
  const typed = config.image === "byType";

  const move = async (item: ContentItem, direction: "up" | "down") => {
    try {
      await writes.move.mutateAsync({ id: item.id, direction });
    } catch (error) {
      void message.error(errorText(error, t));
    }
  };

  const imageCell = (item: ContentItem) => {
    if (!showsImage(config, item.popup_type)) {
      return <Typography.Text type="secondary">{t("content:popupType.text")}</Typography.Text>;
    }
    return item.image_url ? (
      <img
        src={orderedImageUrl(config.kind, region.id, item.id, item.updated_at)}
        alt={item.title}
        style={{ width: 96, height: 38, objectFit: "cover", borderRadius: 4 }}
      />
    ) : (
      <Typography.Text type="secondary">{t("content:image.none")}</Typography.Text>
    );
  };

  const columns: ColumnsType<ContentItem> = [
    ...(config.image !== "optional"
      ? [
          {
            key: "image",
            title: t(typed ? "content:field.imageOrText" : "content:field.image"),
            width: 112,
            render: (_value: unknown, item: ContentItem) => imageCell(item),
          },
        ]
      : []),
    { key: "title", title: t("content:field.title"), dataIndex: "title", sorter: true },
    {
      key: "locale",
      title: t("content:field.language"),
      width: 100,
      render: (_value, item) => languageName(item.locale),
    },
    {
      key: "visibility",
      title: t("content:field.shown"),
      width: 100,
      render: (_value, item) => <VisibilityChip item={item} />,
    },
    {
      key: "window",
      title: t("content:field.window"),
      width: 180,
      render: (_value, item) => <WindowCell item={item} ctx={ctx} />,
    },
    {
      key: "created_at",
      title: t("content:field.registered"),
      width: 150,
      sorter: true,
      render: (_value, item) => formatDateTime(item.created_at, ctx),
    },
    ...(reorderable
      ? [
          {
            key: "order",
            title: t("content:field.order"),
            width: 88,
            render: (_value: unknown, item: ContentItem, index: number) => {
              const position = firstIndex + index;
              return (
                <Flex gap={4} onClick={(event) => event.stopPropagation()}>
                  <Button
                    size="small"
                    icon={<ArrowUpOutlined />}
                    aria-label={t("content:order.up", { title: item.title })}
                    disabled={position === 0 || writes.move.isPending}
                    onClick={() => void move(item, "up")}
                  />
                  <Button
                    size="small"
                    icon={<ArrowDownOutlined />}
                    aria-label={t("content:order.down", { title: item.title })}
                    disabled={position >= total - 1 || writes.move.isPending}
                    onClick={() => void move(item, "down")}
                  />
                </Flex>
              );
            },
          },
        ]
      : []),
  ];

  return (
    <ListPage
      filters={
        <FilterBar
          state={list.state}
          onSearch={list.search}
          onReset={onReset}
          selects={[
            {
              name: "locale",
              label: t("content:field.language"),
              options: locales.supported
                .filter(isSupportedLocale)
                .map((value) => ({ value, label: languageName(value) })),
              width: 150,
            },
            {
              name: "status",
              label: t("content:field.status"),
              options: CONTENT_STATUSES.map((value) => ({
                value,
                label: t(`content:status.${value}`),
              })),
              width: 120,
            },
          ]}
          searchFields={[{ value: "title", label: t("content:field.title") }]}
        />
      }
      tabs={
        <Flex vertical gap={4}>
          <PublishBar
            kind={config.kind}
            region={region}
            canPublish={
              can("app_content.edit") && (meta.data?.provider.capabilities.publish_content ?? false)
            }
          />
          {can("app_content.edit") && !reorderable && (
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("content:order.hint")}
            </Typography.Text>
          )}
        </Flex>
      }
      actions={
        can("app_content.create") && (
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setDrawer({ open: true, item: null })}
          >
            {t(`content:ordered.register.${config.kind}`)}
          </Button>
        )
      }
      bulk={
        bulk && (
          <ContentBulkBar
            kind={config.kind}
            regionId={region.id}
            checked={checked}
            canEdit={can("app_content.edit")}
            canDelete={can("app_content.delete")}
          />
        )
      }
      overlays={
        <OrderedContentDrawer
          config={config}
          defaultLocale={list.state.filters.locale}
          open={drawer.open}
          item={drawer.item}
          region={region}
          canCreate={can("app_content.create")}
          canEdit={can("app_content.edit")}
          canDelete={can("app_content.delete")}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
          extraActions={(values) => (
            <PreviewButton build={() => orderedPreview(config, values(), drawer.item, region)} />
          )}
        />
      }
    >
      <DataTable<ContentItem>
        label={t(`content:ordered.listName.${config.kind}`)}
        query={items}
        columns={columns}
        state={list.state}
        onPage={list.setPage}
        onSort={list.setSort}
        onRowClick={(item) => setDrawer({ open: true, item })}
        checked={
          bulk
            ? {
                ids: checked.ids,
                onChange: checked.set,
                rowLabel: (item) => t("content:bulk.checkRow", { title: item.title }),
              }
            : undefined
        }
      />
    </ListPage>
  );
}
