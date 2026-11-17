// A create/edit form in a side drawer (FR-LIST-05/06). It
// - validates in the browser first (each field's rules), then sends the values;
// - shows the server's field errors next to their fields (fieldErrors.ts), other errors as
//   a toast; a successful save shows "Saved" and closes the drawer;
// - asks before closing (close button, Esc, click outside, Cancel) when a field's value
//   differs from what the drawer opened with (changed and not saved).
//
//   <FormDrawer form={form} open={open} title=... onSubmit={save} onClose={close}
//               fields={["display_name", ...]}>
//     <Form.Item name="display_name" ...>
//   </FormDrawer>
//
// A form with a confirmation step resolves onSubmit with STAY_OPEN (stayOpen.ts) for the
// first step and names its button with submitLabel (e.g. "Check wait", then "Register").
import { App as AntApp, Button, Drawer, Flex, Form, type FormInstance } from "antd";
import { type ReactNode, useEffect, useState } from "react";

import { useT } from "../../i18n/useT";
import { errorText, showFieldErrors } from "./fieldErrors";
import { STAY_OPEN } from "./stayOpen";

interface FormDrawerProps<V> {
  open: boolean;
  title: ReactNode;
  form: FormInstance<V>;
  /** Values the form starts with each time the drawer opens. */
  initialValues: Partial<V>;
  /** Names of the form's fields: to place the server's field errors and to spot changes. */
  fields: readonly string[];
  /** Save; resolve when stored (or with STAY_OPEN to stay open), reject with the ApiError. */
  onSubmit: (values: V) => Promise<unknown>;
  /** Called when the user changes a field (e.g. to drop an estimate made for older values). */
  onValuesChange?: (changed: Partial<V>, all: V) => void;
  /** The save button's text; default "Save". */
  submitLabel?: ReactNode;
  onClose: () => void;
  /** Read-only view: no Save button, closing never asks. */
  readOnly?: boolean;
  /** Extra buttons in the header (e.g. status actions). */
  headerActions?: ReactNode;
  /** The form fields. */
  children: ReactNode;
  /** Shown below the form (e.g. related records). */
  below?: ReactNode;
  width?: number;
}

/** Empty values (undefined, null, "") count as the same; others must be equal. */
function sameValue(a: unknown, b: unknown): boolean {
  const empty = (value: unknown) => value === undefined || value === null || value === "";
  return empty(a) ? empty(b) : a === b;
}

export function FormDrawer<V extends object>({
  open,
  title,
  form,
  initialValues,
  fields,
  onSubmit,
  onValuesChange,
  submitLabel,
  onClose,
  readOnly = false,
  headerActions,
  children,
  below,
  width = 520,
}: FormDrawerProps<V>) {
  const { t } = useT();
  const { message, modal } = AntApp.useApp();
  const [saving, setSaving] = useState(false);

  // A fresh form every time the drawer opens (for a new or another record).
  useEffect(() => {
    if (open) {
      form.resetFields();
      form.setFieldsValue(initialValues as Parameters<typeof form.setFieldsValue>[0]);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps -- only when (re)opened
  }, [open]);

  // Compare values, not "touched": some inputs (e.g. number fields) report a change when they
  // first show their value, although the user changed nothing.
  const hasChanges = () => {
    const start = initialValues as Record<string, unknown>;
    const now = form.getFieldsValue(true) as Record<string, unknown>;
    return fields.some((field) => !sameValue(now[field], start[field]));
  };

  const requestClose = () => {
    if (!open) {
      return; // already closing (e.g. Esc pressed during the closing animation after a save)
    }
    if (readOnly || !hasChanges()) {
      onClose();
      return;
    }
    modal.confirm({
      title: t("list:form.unsavedTitle"),
      content: t("list:form.unsavedText"),
      okText: t("list:form.discard"),
      okButtonProps: { danger: true },
      cancelText: t("list:form.keepEditing"),
      onOk: onClose,
    });
  };

  const save = async (values: V) => {
    setSaving(true);
    try {
      if ((await onSubmit(values)) === STAY_OPEN) {
        return;
      }
      void message.success(t("list:form.saved"));
      onClose();
    } catch (error) {
      if (!showFieldErrors(form, error, fields, t)) {
        void message.error(errorText(error, t));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Drawer
      open={open}
      title={title}
      width={width}
      onClose={requestClose}
      destroyOnHidden
      extra={headerActions}
      footer={
        readOnly ? null : (
          <Flex justify="flex-end" gap={8}>
            <Button onClick={requestClose}>{t("list:form.cancel")}</Button>
            <Button type="primary" loading={saving} onClick={() => form.submit()}>
              {submitLabel ?? t("list:form.save")}
            </Button>
          </Flex>
        )
      }
    >
      <Form<V>
        form={form}
        layout="vertical"
        disabled={readOnly}
        onFinish={(values) => void save(values)}
        onValuesChange={onValuesChange}
        requiredMark
      >
        {children}
      </Form>
      {below}
    </Drawer>
  );
}
