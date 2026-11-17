// Register, edit or read one top banner, spot bubble or popup (FR-APP-01/02): language, ON/OFF,
// title, (popups) type, image or (text popups) rich-text body, link, and publish window in the
// region's wall-clock time.
//
// A save may need several requests (savePlan): register (POST), upload the image (PUT), save
// the changes or turn a new item ON (PATCH), remove the image (DELETE). Once a new item is
// stored the drawer shows it, so a failed upload is retried without registering it twice
// (as for operators, D-100). Delete (app_content.delete) asks first. Accounts without
// app_content.edit see the same drawer read-only.
import { DeleteOutlined } from "@ant-design/icons";
import {
  App as AntApp,
  Button,
  DatePicker,
  Descriptions,
  Flex,
  Form,
  Input,
  Radio,
  Select,
  Switch,
  Typography,
} from "antd";
import { type ReactNode, useMemo, useState } from "react";

import { orderedImageUrl, useOrderedContentWrites } from "../../api/queries";
import type { ContentItem, PopupType, Region } from "../../api/types";
import { useAppConfig } from "../../app/appConfig";
import { errorText } from "../../components/list/fieldErrors";
import { FormDrawer } from "../../components/list/FormDrawer";
import { EMPTY_VALUE, formatContextFor, formatDateTime, timeZoneLabel } from "../../format";
import { isSupportedLocale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import { ImageField } from "./ImageField";
import {
  IMAGE_MAX_MB,
  needsImage,
  newOrderedValues,
  ORDERED_FIELDS,
  type OrderedFormValues,
  type OrderedKindConfig,
  orderedRules,
  orderedValues,
  POPUP_TYPES,
  savePlan,
  showsImage,
} from "./orderedContent";
import { TITLE_MAX } from "./richText";
import { RichTextField } from "./RichTextField";
import { VisibilityChip } from "./VisibilityChip";

interface OrderedContentDrawerProps {
  config: OrderedKindConfig;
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
  extraActions?: (values: () => OrderedFormValues) => ReactNode;
}

const DATE_TIME = "YYYY-MM-DD HH:mm";

export function OrderedContentDrawer(props: OrderedContentDrawerProps) {
  const { config, open, region, defaultLocale, canCreate, canEdit, canDelete, onClose } = props;
  const { t, i18n } = useT();
  const { message, modal } = AntApp.useApp();
  const { locales } = useAppConfig();
  const [form] = Form.useForm<OrderedFormValues>();
  const writes = useOrderedContentWrites(config.kind, region.id);
  /** The item once stored by this drawer (a new one, or the latest answer of a save). */
  const [stored, setStored] = useState<ContentItem | null>(null);
  const item = stored && stored.id === (props.item?.id ?? stored.id) ? stored : props.item;
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(
    () => orderedRules(t, config, { hasStoredImage: Boolean(item?.image_url) }),
    [t, config, item?.image_url],
  );
  const watchedType = Form.useWatch("popup_type", form) as PopupType | undefined;
  const popupType = watchedType ?? item?.popup_type ?? "image";
  const typed = config.image === "byType";

  const languages = locales.supported.filter(isSupportedLocale);
  const startLocale =
    languages.find((code) => code === defaultLocale) ??
    languages.find((code) => code === region.default_locale) ??
    languages[0];
  const initialValues = item
    ? orderedValues(item, region.timezone)
    : newOrderedValues(startLocale ?? "en");
  const readOnly = item ? !canEdit : !canCreate;
  const kindName = t(`content:ordered.kind.${config.kind}`);

  const close = () => {
    setStored(null);
    onClose();
  };

  const submit = async (values: OrderedFormValues) => {
    const plan = savePlan(config, item, values, region.timezone);
    let current = item;
    if (plan.create) {
      current = await writes.create.mutateAsync(plan.create);
      setStored(current); // from now on the drawer edits the stored item
    }
    if (!current) {
      return;
    }
    if (plan.upload) {
      current = await writes.uploadImage.mutateAsync({ id: current.id, file: plan.upload });
      setStored(current);
      form.setFieldValue("file", undefined);
    }
    if (plan.update) {
      current = await writes.update.mutateAsync({ id: current.id, body: plan.update });
      setStored(current);
    }
    if (plan.removeImage) {
      current = await writes.removeImage.mutateAsync(current.id);
      setStored(current);
    }
  };

  const confirmDelete = (current: ContentItem) => {
    modal.confirm({
      title: t("content:ordered.deleteTitle", { kind: kindName }),
      content: t("content:ordered.deleteText", { title: current.title }),
      okText: t("content:article.delete"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.cancel"),
      onOk: async () => {
        try {
          await writes.remove.mutateAsync(current.id);
          void message.success(t("content:ordered.deleted"));
          close();
        } catch (error) {
          void message.error(errorText(error, t));
        }
      },
    });
  };

  const storedSrc =
    item?.image_url != null
      ? orderedImageUrl(config.kind, region.id, item.id, item.updated_at)
      : null;
  const imageNeeded = needsImage(config, popupType);
  const extra = props.extraActions?.(() => ({
    ...initialValues,
    ...form.getFieldsValue(true),
  }));

  return (
    <FormDrawer<OrderedFormValues>
      open={open}
      width={720}
      title={
        item ? (
          <Flex gap={8} align="center" wrap>
            {item.title}
            <VisibilityChip item={item} />
          </Flex>
        ) : (
          t("content:ordered.newTitle", { kind: kindName })
        )
      }
      form={form}
      initialValues={initialValues}
      fields={ORDERED_FIELDS}
      onSubmit={submit}
      onClose={close}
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
        <Form.Item
          name="status"
          label={t("content:field.status")}
          valuePropName="checked"
          rules={rules.status}
          dependencies={["file", "popup_type"]}
          extra={readOnly ? undefined : t("content:ordered.statusHint")}
        >
          <Switch
            checkedChildren={t("content:status.on")}
            unCheckedChildren={t("content:status.off")}
          />
        </Form.Item>
      </Flex>
      <Form.Item name="title" label={t("content:field.title")} rules={rules.title}>
        <Input maxLength={TITLE_MAX} showCount={!readOnly} />
      </Form.Item>
      {/* The type field always exists (hidden for banners and spot bubbles) so the form's
          values keep their shape; only popups show it. */}
      <Form.Item
        name="popup_type"
        label={t("content:field.popupType")}
        rules={rules.popup_type}
        hidden={!typed}
      >
        <Radio.Group
          optionType="button"
          options={POPUP_TYPES.map((value) => ({
            value,
            label: t(`content:popupType.${value}`),
          }))}
        />
      </Form.Item>
      <Form.Item
        name="file"
        label={t("content:field.image")}
        rules={rules.file}
        required={imageNeeded}
        hidden={!showsImage(config, popupType)}
      >
        <ImageField
          storedSrc={storedSrc}
          removable={!imageNeeded || !item || item.status !== "on"}
          readOnly={readOnly}
          alt={item?.title ?? kindName}
          hint={t(`content:ordered.imageHint.${config.kind}`, { max_mb: IMAGE_MAX_MB })}
        />
      </Form.Item>
      <Form.Item
        name="body"
        label={t("content:field.body")}
        rules={rules.body}
        dependencies={["popup_type"]}
        required={typed && popupType === "text"}
        hidden={!typed || popupType !== "text"}
      >
        <RichTextField label={t("content:field.body")} readOnly={readOnly} />
      </Form.Item>
      <Form.Item
        name="link_url"
        label={t("content:field.link")}
        rules={rules.link_url}
        extra={readOnly ? undefined : t("content:ordered.linkHint")}
      >
        <Input inputMode="url" placeholder="https://" maxLength={500} />
      </Form.Item>
      <Typography.Text strong>{t("content:field.window")}</Typography.Text>
      <Typography.Paragraph type="secondary" style={{ fontSize: 12, marginBottom: 8 }}>
        {t("content:ordered.windowHint", { zone: timeZoneLabel(ctx) })}
      </Typography.Paragraph>
      <Flex gap={16} wrap>
        <Form.Item
          name="publish_from"
          label={t("content:field.from")}
          rules={rules.publish_from}
          style={{ minWidth: 220 }}
        >
          <DatePicker showTime={{ format: "HH:mm" }} format={DATE_TIME} style={{ width: "100%" }} />
        </Form.Item>
        <Form.Item
          name="publish_to"
          label={t("content:field.until")}
          rules={rules.publish_to}
          dependencies={["publish_from"]}
          style={{ minWidth: 220 }}
        >
          <DatePicker showTime={{ format: "HH:mm" }} format={DATE_TIME} style={{ width: "100%" }} />
        </Form.Item>
      </Flex>
    </FormDrawer>
  );
}
