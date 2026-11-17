// Register, edit or read one notice (FR-APP-03) or FAQ item (FR-APP-05): language, (FAQ)
// category, title (an FAQ item's question), ON/OFF and a rich-text body (its answer). Saving a
// new one POSTs it; saving an edit PATCHes only what changed (nothing changed: closes without
// a request). Delete (app_content.delete) asks first. Accounts without app_content.edit read
// it in the same, read-only form.
import { DeleteOutlined } from "@ant-design/icons";
import {
  App as AntApp,
  AutoComplete,
  Button,
  Descriptions,
  Flex,
  Form,
  Input,
  Select,
  Switch,
} from "antd";
import { type ReactNode, useMemo } from "react";

import { useArticleWrites, useFaqCategories } from "../../api/queries";
import type { ContentItem, Region } from "../../api/types";
import { useAppConfig } from "../../app/appConfig";
import { errorText } from "../../components/list/fieldErrors";
import { FormDrawer } from "../../components/list/FormDrawer";
import { EMPTY_VALUE, formatContextFor, formatDateTime } from "../../format";
import { isSupportedLocale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import {
  ARTICLE_FIELDS,
  type ArticleFormValues,
  type ArticleKindConfig,
  articleRules,
  articleValues,
  CATEGORY_MAX,
  changedArticleFields,
  newArticleValues,
  toArticleIn,
} from "./articleForm";
import { ContentStatusChip } from "./ContentStatusChip";
import { TITLE_MAX } from "./richText";
import { RichTextField } from "./RichTextField";

interface ArticleDrawerProps {
  config: ArticleKindConfig;
  open: boolean;
  /** The item shown; null registers a new one. Kept while the drawer closes. */
  item: ContentItem | null;
  region: Region;
  /** A new item's language: the list's language filter, else the region's own. */
  defaultLocale?: string;
  canCreate: boolean;
  canEdit: boolean;
  canDelete: boolean;
  onClose: () => void;
  /** Extra buttons next to Delete in the header (the rider-app preview, 10.5). */
  extraActions?: (values: () => ArticleFormValues) => ReactNode;
}

/** The FAQ's categories in use in the chosen language, as suggestions (only for FAQ). */
function CategoryInput(props: {
  regionId: string;
  locale?: string;
  value?: string;
  onChange?: (value: string) => void;
  id?: string;
}) {
  const categories = useFaqCategories(props.regionId, { locale: props.locale });
  const typed = (props.value ?? "").trim().toLowerCase();
  const options = (categories.data ?? [])
    .filter((category) => !typed || category.toLowerCase().includes(typed))
    .map((category) => ({ value: category }));
  return (
    <AutoComplete
      id={props.id}
      value={props.value}
      onChange={props.onChange}
      options={options}
      maxLength={CATEGORY_MAX}
    />
  );
}

export function ArticleDrawer({
  config,
  open,
  item,
  region,
  defaultLocale,
  canCreate,
  canEdit,
  canDelete,
  onClose,
  extraActions,
}: ArticleDrawerProps) {
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const { locales } = useAppConfig();
  const [form] = Form.useForm<ArticleFormValues>();
  const writes = useArticleWrites(config.kind, region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(() => articleRules(t, config), [t, config]);
  const texts = `content:${config.kind}` as const;
  const locale = Form.useWatch("locale", form) as string | undefined;

  const languages = locales.supported.filter(isSupportedLocale);
  const startLocale =
    languages.find((code) => code === defaultLocale) ??
    languages.find((code) => code === region.default_locale) ??
    languages[0];
  const initialValues = item ? articleValues(item) : newArticleValues(startLocale ?? "en");
  const readOnly = item ? !canEdit : !canCreate;

  const submit = async (values: ArticleFormValues) => {
    if (!item) {
      await writes.create.mutateAsync(toArticleIn(config, values));
      return;
    }
    const changes = changedArticleFields(config, item, values);
    if (Object.keys(changes).length > 0) {
      await writes.update.mutateAsync({ id: item.id, body: changes });
    }
  };

  const confirmDelete = (current: ContentItem) => {
    modal.confirm({
      title: t(`${texts}.deleteTitle`),
      content: t(`${texts}.deleteText`, { title: current.title }),
      okText: t("content:article.delete"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          await writes.remove.mutateAsync(current.id);
          void message.success(t(`${texts}.deleted`));
          onClose();
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  const title = item ? (
    <Flex gap={8} align="center" wrap>
      {item.title}
      <ContentStatusChip status={item.status ?? "off"} />
    </Flex>
  ) : (
    t(`${texts}.newTitle`)
  );
  const extra = extraActions?.(() => ({ ...initialValues, ...form.getFieldsValue(true) }));

  return (
    <FormDrawer<ArticleFormValues>
      open={open}
      width={720}
      title={title}
      form={form}
      initialValues={initialValues}
      fields={ARTICLE_FIELDS}
      onSubmit={submit}
      onClose={onClose}
      readOnly={readOnly}
      headerActions={
        (extra || (item && canDelete)) && (
          <Flex gap={8}>
            {extra}
            {item && canDelete && (
              <Button
                size="small"
                danger
                icon={<DeleteOutlined />}
                onClick={() => confirmDelete(item)}
              >
                {t("content:article.delete")}
              </Button>
            )}
          </Flex>
        )
      }
      below={
        item && (
          <Descriptions size="small" column={1} bordered style={{ marginTop: 8 }}>
            <Descriptions.Item label={t("content:field.registered")}>
              {`${formatDateTime(item.created_at, ctx)} · ${item.created_by_name ?? EMPTY_VALUE}`}
            </Descriptions.Item>
            <Descriptions.Item label={t("content:field.lastChanged")}>
              {`${formatDateTime(item.updated_at, ctx)} · ${item.updated_by_name ?? EMPTY_VALUE}`}
            </Descriptions.Item>
          </Descriptions>
        )
      }
    >
      <Flex gap={16} wrap>
        <Form.Item
          name="locale"
          label={t("content:field.language")}
          rules={rules.locale}
          style={{ minWidth: 160 }}
        >
          <Select
            options={languages.map((value) => ({ value, label: t(`shell:language.${value}`) }))}
          />
        </Form.Item>
        {config.hasCategory && (
          <Form.Item
            name="category"
            label={t("content:field.category")}
            rules={rules.category}
            style={{ minWidth: 200 }}
            extra={readOnly ? undefined : t("content:faq.categoryHint")}
          >
            <CategoryInput regionId={region.id} locale={locale} />
          </Form.Item>
        )}
        <Form.Item
          name="status"
          label={t("content:field.status")}
          valuePropName="checked"
          extra={readOnly ? undefined : t("content:article.statusHint")}
        >
          <Switch
            checkedChildren={t("content:status.on")}
            unCheckedChildren={t("content:status.off")}
          />
        </Form.Item>
      </Flex>
      <Form.Item name="title" label={t(`${texts}.titleField`)} rules={rules.title}>
        <Input maxLength={TITLE_MAX} showCount={!readOnly} />
      </Form.Item>
      <Form.Item name="body" label={t(`${texts}.bodyField`)} rules={rules.body} required>
        <RichTextField label={t(`${texts}.bodyField`)} readOnly={readOnly} />
      </Form.Item>
    </FormDrawer>
  );
}
