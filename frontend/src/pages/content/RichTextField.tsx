// A rich-text body inside a form (FR-APP-03): put it in a Form.Item like any input. It loads
// the editor on first use (React.lazy, like the statistics charts, D-141) and counts the text
// against the limit the server checks.
import { Flex, Form, Skeleton, Typography } from "antd";
import { lazy, Suspense } from "react";

import { useT } from "../../i18n/useT";
import { BODY_TEXT_MAX, htmlText } from "./richText";

const RichTextEditor = lazy(() => import("./RichTextEditor"));

interface RichTextFieldProps {
  /** Set by Form.Item. */
  value?: string;
  onChange?: (html: string) => void;
  id?: string;
  /** The accessible name of the editing area (the field's label). */
  label: string;
  readOnly?: boolean;
  max?: number;
}

export function RichTextField({
  value,
  onChange,
  id,
  label,
  readOnly = false,
  max = BODY_TEXT_MAX,
}: RichTextFieldProps) {
  const { t } = useT();
  const { status } = Form.Item.useStatus();
  const count = htmlText(value).length;

  return (
    <Flex vertical gap={4}>
      <Suspense
        fallback={
          <div aria-busy="true" aria-label={t("content:editor.loading")}>
            <Skeleton active paragraph={{ rows: 4 }} title={false} />
          </div>
        }
      >
        <RichTextEditor
          id={id}
          value={value}
          onChange={onChange}
          editable={!readOnly}
          label={label}
          invalid={status === "error"}
        />
      </Suspense>
      {!readOnly && (
        <Typography.Text
          type={count > max ? "danger" : "secondary"}
          style={{ alignSelf: "flex-end", fontSize: 12 }}
          aria-live="polite"
        >
          {t("content:editor.count", { count, max })}
        </Typography.Text>
      )}
    </Flex>
  );
}
