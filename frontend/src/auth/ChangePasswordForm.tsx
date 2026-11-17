// Change your own password (FR-USER-02, D-135): the current password, then the new one typed
// twice. Used in two places: the dialog from the user menu, and the screen a user sees after
// an administrator set their password (new account or reset), before anything else.
//
// The server checks the current password (a wrong one counts as a failed sign-in) and that
// the new one differs; its field errors show under the fields. On success the server ends
// the user's other sessions, and the new AuthSession becomes the app's session.
import { App as AntApp, Button, Form, type FormInstance, Input, Modal } from "antd";
import { useState } from "react";

import { useChangePassword } from "../api/queries";
import type { AuthSession } from "../api/types";
import { errorText, showFieldErrors } from "../components/list/fieldErrors";
import { useT } from "../i18n/useT";
import { useAuth } from "./authContext";

const PASSWORD_MIN = 10; // NFR-SEC-01
const PASSWORD_MAX = 128;
const FIELDS = ["current_password", "new_password"];

export interface PasswordValues {
  current_password: string;
  new_password: string;
  new_password_confirm: string;
}

interface ChangePasswordFormProps {
  /** The form, when a dialog submits it with its own button; otherwise the form makes one. */
  form?: FormInstance<PasswordValues>;
  /** Show the submit button inside the form (the dialog uses its own OK button instead). */
  submitButton?: boolean;
  /** Called with the session after a successful change. */
  onChanged?: (session: AuthSession) => void;
  onSavingChange?: (saving: boolean) => void;
}

export function ChangePasswordForm({
  form: given,
  submitButton = false,
  onChanged,
  onSavingChange,
}: ChangePasswordFormProps) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const { acceptSession } = useAuth();
  const [form] = Form.useForm<PasswordValues>(given);
  const change = useChangePassword();

  const submit = async (values: PasswordValues) => {
    onSavingChange?.(true);
    try {
      const session = await change.mutateAsync({
        current_password: values.current_password,
        new_password: values.new_password,
      });
      void message.success(t("auth:password.changed"));
      acceptSession(session);
      onChanged?.(session);
    } catch (error) {
      form.setFieldValue("current_password", "");
      if (!showFieldErrors(form, error, FIELDS, t)) {
        void message.error(errorText(error, t));
      }
    } finally {
      onSavingChange?.(false);
    }
  };

  const required = { required: true, message: t("errors:field.missing") };
  return (
    <Form<PasswordValues>
      form={form}
      layout="vertical"
      requiredMark
      onFinish={(values) => void submit(values)}
    >
      <Form.Item name="current_password" label={t("auth:password.current")} rules={[required]}>
        <Input.Password autoComplete="current-password" maxLength={PASSWORD_MAX} />
      </Form.Item>
      <Form.Item
        name="new_password"
        label={t("auth:password.new")}
        extra={t("auth:password.hint")}
        rules={[
          required,
          {
            min: PASSWORD_MIN,
            message: t("errors:field.string_too_short", { min_length: PASSWORD_MIN }),
          },
        ]}
      >
        <Input.Password autoComplete="new-password" maxLength={PASSWORD_MAX} />
      </Form.Item>
      <Form.Item
        name="new_password_confirm"
        label={t("auth:password.confirm")}
        dependencies={["new_password"]}
        rules={[
          required,
          ({ getFieldValue }) => ({
            validator: (_rule, value: string | undefined) =>
              !value || value === getFieldValue("new_password")
                ? Promise.resolve()
                : Promise.reject(new Error(t("auth:password.mismatch"))),
          }),
        ]}
      >
        <Input.Password autoComplete="new-password" maxLength={PASSWORD_MAX} />
      </Form.Item>
      {submitButton && (
        <Button type="primary" htmlType="submit" block loading={change.isPending}>
          {t("auth:password.submit")}
        </Button>
      )}
    </Form>
  );
}

/** The user menu's "Change password" dialog. */
export function ChangePasswordDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const { t } = useT();
  const [form] = Form.useForm<PasswordValues>();
  const [saving, setSaving] = useState(false);

  return (
    <Modal
      open={open}
      title={t("auth:password.dialogTitle")}
      okText={t("auth:password.submit")}
      okButtonProps={{ loading: saving }}
      cancelText={t("list:form.cancel")}
      onOk={() => form.submit()}
      onCancel={onClose}
      destroyOnHidden
    >
      <ChangePasswordForm form={form} onSavingChange={setSaving} onChanged={onClose} />
    </Modal>
  );
}
