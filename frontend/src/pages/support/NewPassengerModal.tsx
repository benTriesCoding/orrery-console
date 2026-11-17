// "New passenger" while registering a call (FR-CS-02): a rider calling in without an account
// is registered with a nickname and phone number (staff_registered). A number already
// registered is refused, so the counselor searches for that rider instead.
import { App as AntApp, Checkbox, Form, Input, Modal } from "antd";
import { useMemo, useState } from "react";

import { useCallWrites } from "../../api/queries";
import type { Passenger, PassengerIn, Region } from "../../api/types";
import { errorText, showFieldErrors } from "../../components/list/fieldErrors";
import { formatContextFor, isValidPhone } from "../../format";
import { useT } from "../../i18n/useT";

const FIELDS = ["nickname", "phone", "email", "is_minor"];

interface NewPassengerModalProps {
  open: boolean;
  region: Region;
  onCreated: (passenger: Passenger) => void;
  onClose: () => void;
}

export function NewPassengerModal({ open, region, onCreated, onClose }: NewPassengerModalProps) {
  const { t, i18n } = useT();
  const { message } = AntApp.useApp();
  const [form] = Form.useForm<PassengerIn>();
  const writes = useCallWrites(region.id);
  const [saving, setSaving] = useState(false);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);

  const save = async (values: PassengerIn) => {
    setSaving(true);
    try {
      const passenger = await writes.createPassenger.mutateAsync({
        ...values,
        email: values.email?.trim() || null,
      });
      void message.success(t("support:call.passengerCreated", { id: passenger.public_id }));
      form.resetFields();
      onCreated(passenger);
    } catch (error) {
      if (!showFieldErrors(form, error, FIELDS, t)) {
        void message.error(errorText(error, t));
      }
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal
      open={open}
      title={t("support:call.newPassengerTitle")}
      okText={t("list:form.save")}
      cancelText={t("list:form.cancel")}
      confirmLoading={saving}
      onOk={() => form.submit()}
      onCancel={onClose}
      destroyOnHidden
    >
      <Form<PassengerIn>
        form={form}
        layout="vertical"
        initialValues={{ is_minor: false }}
        onFinish={(values) => void save(values)}
      >
        <Form.Item
          name="nickname"
          label={t("passengers:field.nickname")}
          rules={[
            { required: true, whitespace: true, message: t("errors:field.missing") },
            { max: 40, message: t("errors:field.string_too_long", { max_length: 40 }) },
          ]}
        >
          <Input maxLength={40} />
        </Form.Item>
        <Form.Item
          name="phone"
          label={t("passengers:field.phone")}
          rules={[
            { required: true, whitespace: true, message: t("errors:field.missing") },
            {
              validator: (_rule, value: string | undefined) =>
                !value || isValidPhone(value, ctx)
                  ? Promise.resolve()
                  : Promise.reject(new Error(t("errors:field.phone"))),
            },
          ]}
        >
          <Input maxLength={32} inputMode="tel" />
        </Form.Item>
        <Form.Item name="email" label={t("passengers:field.email")}>
          <Input maxLength={254} inputMode="email" />
        </Form.Item>
        <Form.Item name="is_minor" valuePropName="checked">
          <Checkbox>{t("passengers:field.minor")}</Checkbox>
        </Form.Item>
      </Form>
    </Modal>
  );
}
