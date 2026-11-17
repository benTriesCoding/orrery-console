// The operator drawer (FR-LIST-05/06, FR-FLEET-08): the create form ("Register"), or an
// operator's details with its form and its licence file. Users without edit rights see the
// same drawer read-only.
//
// Save stores the details first (POST or PATCH with the changed fields), then uploads the
// chosen licence file (PUT /operators/{id}/license). After a new operator is stored the drawer
// shows it, so if the upload fails, Save again only retries the upload.
import { UploadOutlined } from "@ant-design/icons";
import { Button, Divider, Flex, Form, Input, Typography, Upload } from "antd";
import { useMemo } from "react";

import { useOperatorWrites } from "../../api/queries";
import type { Operator, Region } from "../../api/types";
import { FormDrawer } from "../../components/list/FormDrawer";
import { formatContextFor } from "../../format";
import { useT } from "../../i18n/useT";
import { LicenseDownload } from "./LicenseDownload";
import {
  changedDetails,
  LICENSE_ACCEPT,
  OPERATOR_FIELDS,
  type OperatorFormValues,
  operatorRules,
  operatorValues,
  toOperatorDetails,
} from "./operatorForm";

interface LicenseInputProps {
  value?: File;
  onChange?: (file: File | undefined) => void;
  /** The operator already has a file: the button replaces it. */
  replaces: boolean;
}

/** Picks one file; nothing is uploaded until the form is saved. */
function LicenseInput({ value, onChange, replaces }: LicenseInputProps) {
  const { t } = useT();
  return (
    <Flex vertical gap={4} align="flex-start">
      <Upload
        accept={LICENSE_ACCEPT}
        maxCount={1}
        showUploadList={false}
        beforeUpload={(file) => {
          onChange?.(file);
          return false; // keep it in the form; Save uploads it
        }}
      >
        <Button icon={<UploadOutlined />}>
          {t(replaces ? "fleet:operator.license.replace" : "fleet:operator.license.choose")}
        </Button>
      </Upload>
      {value && (
        <Flex gap={8} align="center" wrap>
          <Typography.Text>
            {t("fleet:operator.license.selected", { name: value.name })}
          </Typography.Text>
          <Button type="link" size="small" onClick={() => onChange?.(undefined)}>
            {t("fleet:operator.license.remove")}
          </Button>
        </Flex>
      )}
    </Flex>
  );
}

interface OperatorDrawerProps {
  open: boolean;
  /** The operator shown; null = a new one (Register). */
  operator: Operator | null;
  region: Region;
  /** May save (permission and provider allow it). */
  canEdit: boolean;
  /** A new operator was stored: the drawer now shows it. */
  onCreated: (operator: Operator) => void;
  onClose: () => void;
}

export function OperatorDrawer({
  open,
  operator,
  region,
  canEdit,
  onCreated,
  onClose,
}: OperatorDrawerProps) {
  const { t, i18n } = useT();
  const [form] = Form.useForm<OperatorFormValues>();
  const writes = useOperatorWrites(region.id);
  const ctx = useMemo(() => formatContextFor(region, i18n.language), [region, i18n.language]);
  const rules = useMemo(
    () => operatorRules(t, { ctx, storedPhone: operator?.phone }),
    [t, ctx, operator?.phone],
  );

  const save = async (values: OperatorFormValues) => {
    let saved = operator;
    if (!saved) {
      saved = await writes.create.mutateAsync(toOperatorDetails(values));
      onCreated(saved);
    } else {
      const body = changedDetails(saved, values);
      if (Object.keys(body).length > 0) {
        saved = await writes.update.mutateAsync({ id: saved.id, body });
      }
    }
    if (values.file) {
      await writes.uploadLicense.mutateAsync({ id: saved.id, file: values.file });
    }
  };

  return (
    <FormDrawer<OperatorFormValues>
      open={open}
      title={
        operator ? t("fleet:operator.title", { name: operator.name }) : t("fleet:operator.newTitle")
      }
      form={form}
      initialValues={operator ? operatorValues(operator) : {}}
      fields={OPERATOR_FIELDS}
      onSubmit={save}
      onClose={onClose}
      readOnly={!canEdit}
      width={520}
      below={
        operator ? (
          <>
            <Divider />
            <Flex gap={8} align="center">
              <Typography.Text type="secondary">
                {t("fleet:operator.license.current")}
              </Typography.Text>
              <LicenseDownload operator={operator} regionId={region.id} />
            </Flex>
          </>
        ) : null
      }
    >
      <Form.Item name="name" label={t("fleet:operator.field.name")} rules={rules.name}>
        <Input maxLength={100} />
      </Form.Item>
      <Form.Item name="address" label={t("fleet:operator.field.address")} rules={rules.address}>
        <Input maxLength={300} />
      </Form.Item>
      <Form.Item
        name="phone"
        label={t("fleet:operator.field.phone")}
        rules={rules.phone}
        extra={canEdit && operator?.phone.includes("*") ? t("fleet:operator.phoneHint") : undefined}
      >
        <Input maxLength={32} inputMode="tel" />
      </Form.Item>
      <Form.Item
        name="business_reg_no"
        label={t("fleet:operator.field.businessRegNo")}
        rules={rules.business_reg_no}
      >
        <Input maxLength={40} />
      </Form.Item>
      {/* Read-only users only download the current file (below). */}
      {canEdit && (
        <Form.Item
          name="file"
          label={t("fleet:operator.field.license")}
          rules={rules.file}
          extra={t("fleet:operator.license.hint")}
        >
          <LicenseInput replaces={Boolean(operator?.license_file_url)} />
        </Form.Item>
      )}
    </FormDrawer>
  );
}
