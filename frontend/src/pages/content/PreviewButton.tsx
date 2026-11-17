// "Preview" in a content drawer's header: a dialog with the item as the rider app shows it,
// built from the drawer's values when it is opened (so unsaved changes show too, marked as
// such). It also says when the app would not show the item now (OFF, or outside its window).
import { EyeOutlined } from "@ant-design/icons";
import { Alert, Button, Flex, Modal, Tag, Typography } from "antd";
import { useState } from "react";

import { isSupportedLocale } from "../../i18n/resources";
import { useT } from "../../i18n/useT";
import type { Preview } from "./preview";
import { RiderPreview } from "./RiderPreview";

export function PreviewButton({ build }: { build: () => Preview }) {
  const { t } = useT();
  const [preview, setPreview] = useState<Preview | null>(null);
  const locale = preview?.content.locale ?? "";
  const language = isSupportedLocale(locale) ? t(`shell:language.${locale}`) : locale;

  return (
    <>
      <Button size="small" icon={<EyeOutlined />} onClick={() => setPreview(build())}>
        {t("content:preview.open")}
      </Button>
      <Modal
        open={preview !== null}
        title={t("content:preview.title")}
        onCancel={() => setPreview(null)}
        footer={<Button onClick={() => setPreview(null)}>{t("content:preview.close")}</Button>}
        width={420}
        destroyOnHidden
      >
        {preview && (
          <Flex vertical gap={12}>
            <Typography.Text type="secondary" style={{ fontSize: 12 }}>
              {t("content:preview.note", { language })}
            </Typography.Text>
            {preview.unsaved && (
              <div>
                <Tag color="warning">{t("content:preview.unsaved")}</Tag>
              </div>
            )}
            {preview.hidden && (
              <Alert
                type="info"
                showIcon
                message={t(
                  preview.hidden === "off"
                    ? "content:preview.off"
                    : "content:preview.outsideWindow",
                )}
              />
            )}
            <RiderPreview content={preview.content} label={t("content:preview.phone")} />
          </Flex>
        )}
      </Modal>
    </>
  );
}
