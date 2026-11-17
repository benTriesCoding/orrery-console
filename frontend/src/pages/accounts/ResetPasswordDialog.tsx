// Reset another account's password (FR-USER-02, D-134): the administrator types a temporary
// password twice and gives it to the user in person; the user must change it at the next
// sign-in. The reset also ends the account's sessions and lifts a lock from failed logins.
import { App as AntApp, Form, Input, Modal, Typography } from "antd";
import { useState } from "react";

import { useAccountWrites } from "../../api/queries";
import type { AdminAccount } from "../../api/types";
import { errorText, showFieldErrors } from "../../components/list/fieldErrors";
import { useT } from "../../i18n/useT";
import { accountRules } from "./accountForm";

interface ResetValues {
  password: string;
  password_confirm: string;
}

interface ResetPasswordDialogProps {
  /** The account whose password is reset; null = closed. */
  account: AdminAccount | null;
  onDone: (account: AdminAccount) => void;
  onClose: () => void;
}

export function ResetPasswordDialog({ account, onDone, onClose }: ResetPasswordDialogProps) {
  const { t } = useT();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<ResetValues>();
  const writes = useAccountWrites();
  const [saving, setSaving] = useState(false);
  const rules = accountRules(t, account?.role);

  const submit = async ({ password }: ResetValues) => {
    if (!account) {
      return;
    }
    setSaving(true);
    try {
      const updated = await writes.resetPassword.mutateAsync({ id: account.id, password });
      void message.success(t("accounts:reset.done", { name: updated.display_name }));
      onDone(updated);
    } catch (error) {
      if (!showFieldErrors(form, error, ["password"], t)) {
        void message.error(errorText(error, t));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={account !== null}
      title={account ? t("accounts:reset.title", { name: account.display_name }) : null}
      okText={t("accounts:action.resetPassword")}
      okButtonProps={{ danger: true, loading: saving }}
      cancelText={t("list:form.cancel")}
      onOk={() => form.submit()}
      onCancel={onClose}
      destroyOnHidden
    >
      <Typography.Paragraph type="secondary">{t("accounts:reset.text")}</Typography.Paragraph>
      <Form<ResetValues>
        form={form}
        layout="vertical"
        onFinish={(values) => void submit(values)}
        requiredMark
        preserve={false}
      >
        <Form.Item
          name="password"
          label={t("accounts:field.password")}
          rules={rules.password}
          extra={t("accounts:passwordHint")}
        >
          <Input.Password autoComplete="new-password" maxLength={128} />
        </Form.Item>
        <Form.Item
          name="password_confirm"
          label={t("accounts:field.passwordConfirm")}
          dependencies={["password"]}
          rules={rules.password_confirm}
        >
          <Input.Password autoComplete="new-password" maxLength={128} />
        </Form.Item>
      </Form>
    </Modal>
  );
}
