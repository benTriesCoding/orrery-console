// The list of notices (FR-APP-03) or FAQ items (FR-APP-05): filters (language, status, for FAQ
// the category, and a search in the title), a paged table (No., for FAQ the category, title,
// language, status, registered), Register (app_content.create) and a drawer to edit, delete or
// read an item. Newest first unless sorted. App content has no export (requirements 8.1). Notices have
// row checkboxes with bulk actions (FR-APP-03 "select", FR-LIST-08); FAQ does not
// (FR-APP-05 lists no select column).
import { PlusOutlined } from "@ant-design/icons";
import { Button } from "antd";
import type { ColumnsType } from "antd/es/table";
import { useMemo, useState } from "react";

import { useArticles, useFaqCategories } from "../../api/queries";
import type { ArticleListQuery, ContentItem, Region } from "../../api/types";
import { useAppConfig } from "../../app/appConfig";
import { useCurrentUser } from "../../auth/authContext";
import { DataTable } from "../../components/list/DataTable";
import { FilterBar, type SelectFilter } from "../../components/list/FilterBar";
import { ListPage } from "../../components/list/ListPage";
import type { ListOptions } from "../../components/list/listState";
import { useCheckedRows } from "../../components/list/useCheckedRows";
import { useListState } from "../../components/list/useListState";
import { formatContextFor, formatDateTime } from "../../format";
import { isSupportedLocale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import { ArticleDrawer } from "./ArticleDrawer";
import { type ArticleKindConfig, CONTENT_STATUSES } from "./articleForm";
import { ContentBulkBar } from "./ContentBulkBar";
import { ContentStatusChip } from "./ContentStatusChip";
import { articlePreview } from "./preview";
import { PreviewButton } from "./PreviewButton";

const NOTICE_OPTIONS: ListOptions = { filterKeys: ["locale", "status"] };
const FAQ_OPTIONS: ListOptions = { filterKeys: ["locale", "status", "category"] };

interface DrawerState {
  open: boolean;
  item: ContentItem | null;
}

export function ArticleList({ config, region }: { config: ArticleKindConfig; region: Region }) {
  const { t, i18n } = useT();
  const user = useCurrentUser();
  const { locales } = useAppConfig();
  const list = useListState(config.hasCategory ? FAQ_OPTIONS : NOTICE_OPTIONS);
  // The URL's values go to the API as they are; a wrong one comes back as a 422 (shown).
  const query = list.query as ArticleListQuery;
  const items = useArticles(config.kind, region.id, query);
  const categories =
    useFaqCategories(region.id, {
      enabled: config.hasCategory,
      locale: list.state.filters.locale,
    }).data ?? [];
  const [drawer, setDrawer] = useState<DrawerState>({ open: false, item: null });
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const can = (permission: string) => user.permissions.includes(permission);
  const checked = useCheckedRows(JSON.stringify(query), items.data?.items ?? []);
  const bulkKind = config.kind === "faq" ? null : config.kind;
  const bulk = bulkKind !== null && (can("app_content.edit") || can("app_content.delete"));
  const texts = `content:${config.kind}` as const;
  const languageName = (code: string) =>
    isSupportedLocale(code) ? t(`shell:language.${code}`) : code;

  const columns: ColumnsType<ContentItem> = [
    ...(config.hasCategory
      ? [
          {
            key: "category",
            title: t("content:field.category"),
            dataIndex: "category",
            width: 140,
            sorter: true,
          },
        ]
      : []),
    { key: "title", title: t(`${texts}.titleField`), dataIndex: "title", sorter: true },
    {
      key: "locale",
      title: t("content:field.language"),
      width: 120,
      render: (_value, item) => languageName(item.locale),
    },
    {
      key: "status",
      title: t("content:field.status"),
      width: 100,
      render: (_value, item) => <ContentStatusChip status={item.status ?? "off"} />,
    },
    {
      key: "created_at",
      title: t("content:field.registered"),
      width: 180,
      sorter: true,
      render: (_value, item) => formatDateTime(item.created_at, ctx),
    },
  ];

  const selects: SelectFilter[] = [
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
      options: CONTENT_STATUSES.map((value) => ({ value, label: t(`content:status.${value}`) })),
      width: 120,
    },
    ...(config.hasCategory
      ? [
          {
            name: "category",
            label: t("content:field.category"),
            options: categories.map((value) => ({ value, label: value })),
            width: 180,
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
          onReset={list.reset}
          selects={selects}
          searchFields={[{ value: "title", label: t(`${texts}.titleField`) }]}
        />
      }
      actions={
        can("app_content.create") && (
          <Button
            type="primary"
            icon={<PlusOutlined />}
            onClick={() => setDrawer({ open: true, item: null })}
          >
            {t(`${texts}.register`)}
          </Button>
        )
      }
      bulk={
        bulk &&
        bulkKind && (
          <ContentBulkBar
            kind={bulkKind}
            regionId={region.id}
            checked={checked}
            canEdit={can("app_content.edit")}
            canDelete={can("app_content.delete")}
          />
        )
      }
      overlays={
        <ArticleDrawer
          config={config}
          open={drawer.open}
          item={drawer.item}
          region={region}
          defaultLocale={list.state.filters.locale}
          canCreate={can("app_content.create")}
          canEdit={can("app_content.edit")}
          canDelete={can("app_content.delete")}
          onClose={() => setDrawer((current) => ({ ...current, open: false }))}
          extraActions={(values) => (
            <PreviewButton build={() => articlePreview(config, values(), drawer.item, region)} />
          )}
        />
      }
    >
      <DataTable<ContentItem>
        label={t(`${texts}.listName`)}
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
