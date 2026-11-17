// An image inside a form (banners, spot bubbles, popups): shows the stored image or the newly
// chosen one, and lets the user choose, replace or remove it. Nothing is uploaded until the
// form is saved (the value is an ImageChoice). The preview of a chosen file is a data: URL,
// which the console's Content-Security-Policy allows for images (D-038).
import { DeleteOutlined, PictureOutlined, UploadOutlined } from "@ant-design/icons";
import { Button, Flex, theme, Typography, Upload } from "antd";

import { useT } from "../../i18n/useT";
import type { ImageChoice } from "./orderedContent";

interface ImageFieldProps {
  /** Set by Form.Item. */
  value?: ImageChoice;
  onChange?: (value: ImageChoice) => void;
  id?: string;
  /** The stored image's address, or null when there is none. */
  storedSrc: string | null;
  /** Offer "Remove" for a stored image. */
  removable: boolean;
  readOnly?: boolean;
  /** Shown under the buttons, e.g. the recommended size. */
  hint?: string;
  /** The accessible description of the image (the item's title). */
  alt: string;
}

function readPreview(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(reader.error ?? new Error("unreadable file"));
    reader.readAsDataURL(file);
  });
}

export function ImageField({
  value,
  onChange,
  id,
  storedSrc,
  removable,
  readOnly = false,
  hint,
  alt,
}: ImageFieldProps) {
  const { t } = useT();
  const { token } = theme.useToken();
  const shown = typeof value === "object" ? value.preview : value === "remove" ? null : storedSrc;
  const hasImage = Boolean(shown);

  return (
    <Flex vertical gap={8} id={id}>
      <div
        style={{
          width: "100%",
          maxWidth: 375,
          aspectRatio: "5 / 2",
          border: `1px dashed ${token.colorBorder}`,
          borderRadius: token.borderRadius,
          background: token.colorFillQuaternary,
          display: "flex",
          alignItems: "center",
          justifyContent: "center",
          overflow: "hidden",
        }}
      >
        {shown ? (
          <img
            src={shown}
            alt={alt}
            style={{ width: "100%", height: "100%", objectFit: "cover" }}
          />
        ) : (
          <Typography.Text type="secondary">
            <PictureOutlined /> {t("content:image.none")}
          </Typography.Text>
        )}
      </div>
      {!readOnly && (
        <Flex gap={8} wrap align="center">
          <Upload
            accept="image/png,image/jpeg"
            maxCount={1}
            showUploadList={false}
            beforeUpload={(file) => {
              void readPreview(file).then((preview) => onChange?.({ file, preview }));
              return false; // nothing is sent until the form is saved
            }}
          >
            <Button icon={<UploadOutlined />}>
              {t(hasImage ? "content:image.replace" : "content:image.choose")}
            </Button>
          </Upload>
          {typeof value === "object" && (
            <Button onClick={() => onChange?.(undefined)}>{t("content:image.undo")}</Button>
          )}
          {value === undefined && storedSrc && removable && (
            <Button danger icon={<DeleteOutlined />} onClick={() => onChange?.("remove")}>
              {t("content:image.remove")}
            </Button>
          )}
          {value === "remove" && (
            <Button onClick={() => onChange?.(undefined)}>{t("content:image.keep")}</Button>
          )}
        </Flex>
      )}
      {!readOnly && hint && (
        <Typography.Text type="secondary" style={{ fontSize: 12 }}>
          {hint}
        </Typography.Text>
      )}
    </Flex>
  );
}
